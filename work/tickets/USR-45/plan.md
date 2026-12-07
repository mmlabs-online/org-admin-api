Status: READY

# Plan — USR-45: App credential scope `mail:send` and an introspection endpoint for mail-service

## Scope summary
Sources quoted:

- Ticket `work/tickets/USR-45/ticket.md` § Scope: "New runtime scope `mail:send`. No org-admin-api route accepts it (it is
  only ever introspected); issuable for any enabled app. ADR: the `admin` app (org-admin-api) may also hold `mail:send` …"
  · "New runtime scope `credentials:introspect`, issuable only for the app with key `mail-service` (refused for any other
  app, `admin` included)." · "`POST /api/v1/app-credentials/introspect` with JSON `{"token": "mmak_…"}` → `200
  {"active": true, "app_key": "…", "scope": "mail:send"}` or `200 {"active": false}`. Class 4 route; caller = a
  `credentials:introspect` key." · "One migration: extend the `scope_valid` CHECK with both scopes; reversible
  `downgrade()`" · "Route in `APP_CREDENTIAL` of `tests/test_route_auth_classes.py`; R3 class 4 text in `CLAUDE.md`;
  contract in `docs/consumers.md`."
- Consumer (read-only) `/home/user/mail-service/docs/spec-v1.md`: M5 (line 14) "Callers authenticate with an
  org-admin-api app credential (`mail:send`)"; R3 (line 65) "New org-admin-api endpoint to introspect a key (§6.3),
  result cached 60 s; an ADR there allows `mail:send` for the `admin` app"; R4 (line 66) "The service must be public …
  Per-IP rate limit **before** auth, key check …"; §6.3 (lines 207-214) "`POST /api/v1/app-credentials/introspect
  {token}` → `{active, app_key, scope}`. Result cached 60 s (a revoked key works for ≤ 60 s). If org-admin-api is down,
  cached keys keep working; unknown keys get `503 auth_unavailable`."
- `CLAUDE.md` R3 class 4 (a): "opaque keys … stored only as a SHA-256 hash … no CORS, rate-limited (per IP before auth;
  runtime scopes also per key after auth), accepted only on the routes its ADR lists for it (registry:
  `tests/test_route_auth_classes.py`) … a key of the wrong type or an admin JWT → 401".
- ADR-0021 §1/§11 and ADR-0022 §1 (line 27: "All three are refused for the `admin` app at issuance") — amended by the
  new ADR-0031 for `mail:send`.
- ⚠️ Spec conflict flagged (as the ticket does): no section of `docs/spec-v1.md` covers serving another service's
  credentials. This plan adds one dated bullet to spec §5.8 and ADR-0031; Ming confirms at the plan gate (Blocking
  question 1).
- `work/decisions.md`: nothing on mail, introspection or credentials (grepped).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | A `mail:send` key can be issued for a normal app and for `admin`; a `credentials:introspect` key only for `mail-service` (other apps → 409 refusal; `admin` → `admin_app`); `limits:write` rules unchanged. | `tests/test_app_credentials_api.py` › `test_issue_mail_send_for_normal_app_201`, `test_issue_mail_send_for_admin_app_201`, `test_issue_introspect_for_mail_service_201`, `test_issue_introspect_for_other_app_409`, `test_issue_introspect_for_admin_app_409`, existing `test_issue_manifest_for_admin_app_still_409` / `test_admin_app_refuses_usage_scopes` / `scope_not_available` test still green |
| 2 | Introspection with a `credentials:introspect` key returns `active: true`, `app_key`, `scope` for an active `mail:send` key, and the byte-identical `{"active": false}` body for unknown, malformed, wrong-secret, revoked, wrong-scope, disabled-app and deployer tokens. | `tests/test_app_credential_introspect.py` › `test_active_mail_send_key`, `test_admin_app_mail_send_key_active`, `test_inactive_tokens_identical_body` (parametrized over the 8 cases, asserts `resp.content == b'{"active":false}'`), `test_disable_app_flips_to_inactive`, `test_introspect_key_itself_inactive` |
| 3 | Calling introspection with any other key type or scope, an admin JWT or no auth → 401/403 as R3 class 4; a `mail:send` key is accepted on no org-admin-api route. | `tests/test_app_credential_introspect.py` › `test_no_auth_401`, `test_admin_jwt_401`, `test_deployer_key_401`, `test_other_app_key_403_mismatch`, `test_mail_service_wrong_scope_403`, `test_disabled_mail_service_403`, `test_query_key_param_ignored`; `tests/test_route_auth_classes.py` › extended `test_app_credential_allow_list_is_exact`, new `test_mail_send_scope_accepted_nowhere`, `test_mail_send_key_rejected_on_every_route`; parametrized class-4 tests (no CORS, 401, admin JWT, OpenAPI) pick the route up automatically |
| 4 | Rate limits (per IP before auth, per key after auth) tested; `Cache-Control: no-store`; no token value in logs, audit rows or error bodies (fake key). | `tests/test_app_credential_introspect.py` › `test_per_ip_429`, `test_per_key_429`, `test_failed_auth_ip_429`, `test_inactive_results_never_count_as_auth_failures`, `test_cache_control_no_store` (active and inactive), `test_token_never_logged_audited_or_echoed` (caplog + `audit_log` rows + 422 body) |
| 5 | Migration upgrade/downgrade round-trip; `uv run alembic check` clean. | `tests/test_app_credential_scope_migration.py` › `test_mail_scopes_round_trip`, `test_model_check_matches_db_check`; `uv run alembic check` in a local run |
| 6 | New ADR, R3 text, spec line and `docs/consumers.md` contract added. | Reviewer reads `docs/adr/0031-mail-service-introspection.md`, `CLAUDE.md` R3/R9 diff, spec §5.8 bullet, `docs/consumers.md` new section (content per "ADR outline" and "Consumer contract" below) |
| 7 | `make check` green (R8). | `make check` |

## Ming verification after merge
- Register the `mail-service` app in production (`join_policy=closed`, no origins, no roles) and issue its
  `credentials:introspect` key (`admin:*`), store it only in mail-service's deploy env; issue `mail:send` keys for
  simap, calechip and `admin`. Then from mail-service staging/production: an introspection of a real `mail:send` key
  answers `active: true`. (Ming's step; goes to `work/ming-todo.md` after merge, per the ticket's Out of scope.)

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/modules/app_credentials/models.py` | Enum `MAIL_SEND = "mail:send"`, `CREDENTIALS_INTROSPECT = "credentials:introspect"` (lines 17-25); both in `RUNTIME_SCOPES` (28-36); CHECK text (46-49) widened to 8 values, byte-identical to the migration; constant `MAIL_SERVICE_APP_KEY = "mail-service"` | AC1, AC5; scope enum feeds schemas (`schemas.py:17,34`) | **High** |
| `app/modules/app_credentials/service.py` | `issue()` (122-129): admin allow-set `{RELEASES, MAIL_SEND}`, `credentials:introspect` only for `mail-service` (new reason `scope_not_allowed_for_app`); private `_lookup(raw)` shared by `authenticate` (165-180) and new `introspect(token)`; `IntrospectionResult` dataclass | AC1, AC2 | **High** |
| `app/modules/app_credentials/deps.py` | Base class `AppCredentialAuth` holding `__init__` + shared `_authenticate(request, path_key, …)` (current body of `__call__`, lines 49-71); `RequireAppCredential(AppCredentialAuth)` keeps `__call__(…, key, …)`; new `RequireServiceCredential(AppCredentialAuth)` whose `__call__` has no `key` and passes `MAIL_SERVICE_APP_KEY`; `IntrospectCredentialDep` | AC3; path-less route (consult finding: `key` would become a query param) | **High** |
| `app/modules/app_credentials/schemas.py` | `CredentialIntrospect` (`token: str`, `extra="forbid"`), `CredentialIntrospection` (`active: bool`, `app_key: str \| None`, `scope: str \| None`) | AC2 | **High** |
| `app/modules/app_credentials/introspect_router.py` (new) | `POST /app-credentials/introspect`, own router without `current_admin` | AC2-AC4 (must not sit on `router.py`, which carries `current_admin` → Bearer class + admin CORS) | **High** |
| `app/modules/app_credentials/router.py` | 409 description at line 33 lists `scope_not_allowed_for_app` and the new admin rule | AC1 (OpenAPI accuracy) | **High** |
| `app/api/router.py` | `include_router(app_credentials_introspect_router)` | Mount the route | no |
| `app/core/rate_limit.py` | `Scope` + `_LIMITS` `"credential_introspect"`; `SubjectScope` + `_SUBJECT_LIMITS` `"credential_introspect_key"`; `FailureScope` + `_FAILURE_LIMITS` `"credential_introspect_auth_failed"` | AC4 | **High** |
| `app/core/config.py` | 6 settings next to the `usage_*` block (lines 144-152), defaults below | AC4, R5 | **High** |
| `.env.example` | The 6 new names, no values (next to `USAGE_*`) | R5 | **High** |
| `app/modules/audit/actions.py` | `APP_CREDENTIAL_INTROSPECTED = "app_credential.introspected"` next to lines 63-64 (denied rows only) | R4 parity with other class-4 routes | no |
| `migrations/versions/20261207_<rev>_usr45_mail_credential_scopes.py` (new) | Widen `ck_app_credentials_scope_valid`; downgrade deletes new-scope rows then restores the 6-value CHECK | AC5, R2 | **High** |
| `tests/test_app_credential_introspect.py` (new) | Endpoint tests (AC2-AC4) | R8 | no |
| `tests/test_app_credentials_api.py` | Issuance matrix tests (AC1), next to lines 295-420 | R8 | no |
| `tests/test_app_credential_scope_migration.py` | Round-trip + model/DB CHECK drift test (copy 139-170) | AC5 | no |
| `tests/test_route_auth_classes.py` | `INTROSPECT` constant + `APP_CREDENTIAL` entry `{"credentials:introspect"}` (lines 64-83); `isinstance(call, AppCredentialAuth)` in `test_app_credential_allow_list_is_exact` (315-338) + `lock is False` for the route; two `mail:send` tests | AC3 | no |
| `docs/adr/0031-mail-service-introspection.md` (new) | Decision record (outline below) | AC6; decision outlives the ticket | no |
| `docs/consumers.md` | New section "Verifying app credentials (mail-service only; USR-45, ADR-0031)" after "Metering AI usage…" (line 355) | AC6 | no |
| `docs/spec-v1.md` | One dated bullet in §5.8 after line 98 | AC6; spec gap flagged by ticket | no |
| `CLAUDE.md` | R3 class 4 (a): both scopes; R9: exception for the introspect verb route (200, not 201) | AC6; R9 needs it (consult finding) | no (Medium) |

Risk tier: **High** (migrations, `app/core/**`, `app/modules/app_credentials/**`, `.env.example`).

## Data model / migration
- Table `app_credentials`: no new column or index. Lookup stays on the unique `key_id`; the partial index
  `ix_app_credentials_app_id_scope_active` keeps serving `MAX_ACTIVE = 2` per (app, scope) for the new scopes.
- Revision: `down_revision = "e7b2c4f9a316"` (from `uv run alembic heads` on 2026-12-07: `e7b2c4f9a316 (head)`;
  re-run before generating — not ADM-042's `c91e4b7a3d58`). File via `make migration m="usr45 mail credential scopes"`,
  then hand-written (Alembic does not compare CHECKs).
- `upgrade()`: `op.drop_constraint(op.f("ck_app_credentials_scope_valid"), "app_credentials", type_="check")`;
  `op.create_check_constraint(op.f("ck_app_credentials_scope_valid"), "app_credentials", "scope IN ('manifest',
  'releases', 'org-members:read', 'usage:read', 'usage:write', 'limits:write', 'mail:send',
  'credentials:introspect')")` — exact text identical to `models.py`.
- `downgrade()`: `DELETE FROM app_credentials WHERE scope IN ('mail:send', 'credentials:introspect')`, then drop and
  recreate the CHECK with the current 6-value text (copy from `models.py:46-49` as it is today). Docstring: "Downgrade
  deletes (= revokes) every `mail:send` and `credentials:introspect` key; mail-service loses auth until keys are
  re-issued after a re-upgrade." Same pattern as USR-29 / ADM-042.
- Lock: DROP/ADD CONSTRAINT takes ACCESS EXCLUSIVE and scans a table of a few dozen rows; no `NOT VALID` needed.
  Migrations run as a separate deploy step before the new code.

## API contract
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/api/v1/app-credentials/introspect` | Header `Authorization: Bearer mmak_…` (a `credentials:introspect` key of app `mail-service`); JSON body `{"token": "<string>"}`, `extra="forbid"`, body ≤ 1024 bytes, read after auth with `read_json_body` (timeout 5 s) | `200 {"active": true, "app_key": "<app key>", "scope": "mail:send"}` or `200 {"active": false}` (no other fields, `response_model_exclude_none=True`); always `Cache-Control: no-store` | 200; 401 (no/unknown/malformed/revoked caller key, admin JWT, deployer key; `WWW-Authenticate: Bearer realm="app"`); 403 `app_credential_mismatch` (caller key of another app), `app_credential_scope` (mail-service key of another scope), `app_disabled`; 411; 413; 415; 422 (missing/non-string `token`, extra field; no values echoed); 429 (per-IP, per-key, failed-auth) | R3 class 4 (a): app credential, scope `credentials:introspect`, app fixed by the server to `mail-service`. No `admin:*`. No CORS. |
| POST | `/api/v1/apps/{key}/credentials` (existing) | `{"scope": "mail:send" \| "credentials:introspect" \| …}` | unchanged | new 409 reason `scope_not_allowed_for_app` (credentials:introspect for an app other than `mail-service`/`admin`); `admin_app` for `admin` + any scope other than `releases`/`mail:send` | `admin:apps:write` + `admin:*` (unchanged) |
| GET | `/api/v1/apps/{key}/credentials` (existing) | — | `scope` enum gains two values (additive) | unchanged | unchanged |

Semantics of `active: true`: the token parses as `mmak_<key_id>_<secret>`, the row exists, the SHA-256 compares equal
(`hmac.compare_digest`), `revoked_at IS NULL`, the app is `active`, and `scope == "mail:send"`. Anything else
(including a `credentials:introspect` key, a `mmdk_` deployer key, a JWT, an empty string, a 900-char string inside
the 1 KiB body cap — i.e. any string) → `{"active": false}`; never a reason. `app_key` for the `admin` app's key is `"admin"`.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_app_credentials_api.py` › `test_issue_mail_send_for_normal_app_201` | AC1 |
| › `test_issue_mail_send_for_admin_app_201` | AC1 (ADR-0031 amendment) |
| › `test_issue_introspect_for_mail_service_201` | AC1 |
| › `test_issue_introspect_for_other_app_409` (reason `scope_not_allowed_for_app`) | AC1 |
| › `test_issue_introspect_for_admin_app_409` (reason `admin_app`) | AC1 |
| › `test_mail_send_credential_limit_per_scope` (third active key → 409 `credential_limit`) | AC1 |
| existing `test_issue_manifest_for_admin_app_still_409`, `test_admin_app_refuses_usage_scopes`, `scope_not_available` test | AC1 (`limits:write` and admin rules unchanged) |
| `tests/test_app_credential_introspect.py` › `test_active_mail_send_key` (body exactly `{"active":true,"app_key":"simap","scope":"mail:send"}`) | AC2 |
| › `test_admin_app_mail_send_key_active` (`app_key == "admin"`) | AC2 |
| › `test_inactive_tokens_identical_body` — parametrized: unknown key_id, malformed, wrong secret, revoked, `manifest` scope, `usage:write` scope, disabled app, deployer `mmdk_` key; each `resp.content == b'{"active":false}'` | AC2 |
| › `test_introspect_key_itself_inactive` | AC2 |
| › `test_disable_app_flips_to_inactive` | AC2 |
| › `test_active_touches_target_last_used_throttled` (set once; second call within 60 s leaves it; inactive never writes) | Decision D-4 below |
| › `test_no_auth_401`, `test_admin_jwt_401`, `test_deployer_key_401` (`WWW-Authenticate: Bearer realm="app"`) | AC3 |
| › `test_other_app_key_403_mismatch` (simap `mail:send` key as caller; denied audit row `app_credential.introspected`) | AC3, R4 |
| › `test_mail_service_wrong_scope_403` (mail-service `releases` key; denied audit row) | AC3, R4 |
| › `test_disabled_mail_service_403` (`app_disabled`) | AC3 |
| › `test_query_key_param_ignored` (`?key=simap` with a simap key → still 403 mismatch) | AC3 (consult finding: no query-controlled app match) |
| › `test_missing_token_422`, `test_extra_field_422`, `test_body_too_large_413`, `test_wrong_content_type_415` | Validation (R8) |
| › `test_per_ip_429` (`make_client(credential_introspect_rate_limit=1)`), `test_per_key_429` (`credential_introspect_key_rate_limit=2`), `test_failed_auth_ip_429` (`credential_introspect_auth_failed_rate_limit=2`) | AC4 |
| › `test_inactive_results_never_count_as_auth_failures` (failed-auth limit 1; 5 inactive introspections, then an active one → all 200) | AC4, ticket note on USR-41 |
| › `test_cache_control_no_store` (active and inactive) | AC4 |
| › `test_token_never_logged_audited_or_echoed` (fake well-formed `mmak_` value with a recognisable secret; assert absent from `caplog.text`, every `audit_log` row's JSON, and a 422 body) | AC4, R5, R11 |
| › `test_no_audit_row_on_success` | Audit choice |
| `tests/test_route_auth_classes.py` › `test_app_credential_allow_list_is_exact` (extended: `AppCredentialAuth`, introspect route `{"credentials:introspect"}`, `lock is False`) | AC3 |
| › `test_mail_send_scope_accepted_nowhere` (no `APP_CREDENTIAL` value contains `mail:send`) | AC3 |
| › `test_mail_send_key_rejected_on_every_route` (a stoktok `mail:send` key on every `APP_CREDENTIAL_ROUTES` route → 403 `app_credential_scope`/`app_credential_mismatch`; on every `BEARER`/`SELF_SCOPED` route → 401) | AC3 |
| existing parametrized class-4 tests (`test_app_credential_route_no_cors`, `…_401_without_credential`, `test_admin_jwt_on_app_credential_route_401`, `test_openapi_bearer_scheme`, `test_cors_matcher_agrees_with_bearer_map`, `test_allow_lists_have_no_stale_entries`) | AC3, no CORS (automatic once the route is in `APP_CREDENTIAL`) |
| `tests/test_app_credential_scope_migration.py` › `test_mail_scopes_round_trip` (insert both scopes + a `manifest` row; downgrade to `e7b2c4f9a316`: new-scope rows gone, `manifest` kept, old CHECK rejects `mail:send`; upgrade back to head) | AC5 |
| › `test_model_check_matches_db_check` (every `AppCredentialScope` value appears in `pg_get_constraintdef` of `ck_app_credentials_scope_valid`, and the count matches) | AC5 (drift guard; `alembic check` does not cover CHECKs) |

## Approach
1. **Migration + model** (R2): enum, `RUNTIME_SCOPES` (both new scopes: runtime = no app lock, throttled touch;
   ADR-0022 §3), CHECK text, `MAIL_SERVICE_APP_KEY` in `app_credentials/models.py` (not `rbac/models.py`, to keep RBAC
   untouched). Migration as above. `uv run alembic check`.
2. **Issuance** (`service.py:122-129`), in this order: admin allow-set (`app.key == ADMIN_APP_KEY and scope not in
   {RELEASES, MAIL_SEND}` → `admin_app`, message "The admin app may hold only releases and mail:send credentials");
   `scope == CREDENTIALS_INTROSPECT and app.key != MAIL_SERVICE_APP_KEY` → `_refusal("This scope is reserved for the
   mail-service app", "scope_not_allowed_for_app")`; disabled; `limits:write`; `credential_limit` — unchanged.
3. **Shared lookup** (`service.py`): `_lookup(raw) -> tuple[row, app] | tuple[reason, key_id|None]` doing parse →
   `get_with_app` → `compare_digest` → revoked. `authenticate` maps a reason to `_reject(reason, key_id)` exactly as
   today (behaviour unchanged; existing tests prove it). One path for both callers avoids drift (security consult).
4. **`introspect(token) -> IntrospectionResult | None`**: `_lookup`, then `app.status == ACTIVE` and
   `row.scope == MAIL_SEND`; on success `touch_last_used_throttled(row.id, interval_seconds=60)` and return
   `IntrospectionResult(app_key, scope)`. Never raises for the subject token, never audits, never calls `_reject`. One
   `logger.info("app_credential_introspected caller=%s target=%s active=%s reason=%s", …)` with key ids only (public,
   ADR-0016 §3); `target="-"` when the token did not parse; the raw token is never formatted into anything.
5. **Dependency** (`deps.py`): move `__init__` and the try/except body to `AppCredentialAuth._authenticate(request,
   raw, path_key, session, ctx)`; `RequireAppCredential.__call__` keeps today's signature and delegates;
   `RequireServiceCredential.__call__(request, session, ctx, credentials)` delegates with `MAIL_SERVICE_APP_KEY`.
   `IntrospectCredentialDep = RequireServiceCredential(CREDENTIALS_INTROSPECT, AuditAction.APP_CREDENTIAL_INTROSPECTED,
   lock=False, failed_auth_scope="credential_introspect_auth_failed")`. Caller check order is then the existing one:
   401s → disabled → other app (403 mismatch, audited denied) → scope (403 scope, audited denied) → throttled touch.
6. **Router** (`introspect_router.py`, R1 HTTP only): `APIRouter(prefix="/app-credentials", tags=["app-credentials"])`;
   `dependencies=[rate_limit("credential_introspect")]` (per IP, first) → `IntrospectCredentialDep` →
   `enforce_subject_limit(request, "credential_introspect_key", caller.key_id)` → `read_json_body(request,
   CredentialIntrospect, cap=1024, timeout_s=5)` → service → `Cache-Control: no-store`. `requestBody` via
   `inline_schema`, `responses` for 401/403/411/413/415/422/429 (copy `usage/app_router.py:35-58`). `summary` states
   "mail-service only".
7. **Rate limits + config** (R5): settings `credential_introspect_rate_limit=600`,
   `credential_introspect_rate_window_seconds=60`, `credential_introspect_key_rate_limit=600`,
   `credential_introspect_key_rate_window_seconds=60`, `credential_introspect_auth_failed_rate_limit=20`,
   `credential_introspect_auth_failed_rate_window_seconds=60` (all `Field(ge=1)`); names in `.env.example`.
8. **Audit action** + **route registry tests** + **docs** (ADR-0031, consumers contract, spec bullet, CLAUDE.md R3/R9).
9. `make check`, `uv run alembic check`.

Rules: R1 (router → service → repository; service raises `AppError` subclasses only for issuance), R2 (step 1), R3
(class 4, registry), R4 (no success audit — read with no state change except the throttled touch, precedent ADR-0022
§9; denied caller calls audited in the same transaction by `_denied`), R5 (step 7), R6 (existing envelope; 200 body is
not an error), R8 (tests above), R9 (CLAUDE.md exception), R11 (token never logged; hash-only storage unchanged).

### ADR-0031 outline (`docs/adr/0031-mail-service-introspection.md`, Status: Accepted at plan gate)
1. Context: mail-service M5/R3/§6.3; keys are hash-only, so mail-service cannot verify `mmak_` keys alone.
2. Decision §1 Scopes: `mail:send` (runtime; accepted on no org-admin-api route; issuable for any enabled app and for
   `admin` — amends ADR-0021 §1/§11 and ADR-0022 §1); `credentials:introspect` (runtime; only app key `mail-service`;
   reason `scope_not_allowed_for_app`; `admin` → `admin_app`). `MAX_ACTIVE = 2` per scope unchanged.
3. §2 Route: `POST /api/v1/app-credentials/introspect`, class 4 with the app fixed by the server (amends ADR-0016 §1:
   first class-4 route without `{key}`); dependency `RequireServiceCredential`; R9 exception (200, verb).
4. §3 Semantics: `active` rule, single inactive body, JSON (RFC 7662-shaped, not RFC 7662: JSON body, no form
   encoding); not related to ADR-0005 "no introspection" (that is about JWTs; access tokens still have none).
5. §4 Limits: per IP 600/60 s, per key 600/60 s, failed-auth 20/60 s; inactive answers never count as auth failures;
   in-process buckets (ADR-0002; multiplied if workers are added).
6. §5 Audit and logging: no row on success; denied caller rows `app_credential.introspected`; log line with key ids.
7. §6 `last_used_at`: throttled touch of the target on `active: true`.
8. §7 Accepted risks: oracle (bounded to `mail:send`, one caller, revocable at once); revocation lag ≤ 60 s + one
   request; DoS coupling with the public mail-service (mitigated by the consumer contract); hard-coded app key
   `mail-service` (immutable app keys; register it before any other use of the name); downgrade deletes the keys.
9. §8 Ops (Ming): register `mail-service` with `join_policy=closed`, no origins, no roles; issue keys via `admin:*`;
   runtime keys live only in runtime deploy envs (ADR-0022 §2), org-admin-api's `mail:send` key included.
10. Rejected: reusing `authenticate` for the subject token; `?key=` query param; token exchange/JWT (mail-service §6.3);
    network allowlist for the route (breaks if mail-service moves; key + limits suffice for v1); restricting the
    `mail-service` app to `credentials:introspect` only (see D-6).

### Consumer contract for `docs/consumers.md` (obligations for mail-service; no code here)
- Only `200` with `active: true` grants access; `{"active": false}` → reject the caller (401 at mail-service).
- Check the `mmak_` format locally before calling; never send anything else.
- Positive cache ≤ 60 s; negative cache of `active: false` 60 s, keyed by SHA-256 of the token, bounded size.
- Any non-200 (401, 403, 429, 5xx, timeout) is "unavailable", never `active: false` and never active → mail-service
  `503 auth_unavailable`; honour `Retry-After`.
- Stale-on-error bounded: a cached positive entry may be served at most 15 min past its expiry while introspection is
  unavailable, never indefinitely (Blocking question 2).
- Per-IP limit before introspecting (mail-service R4 already says so); the `credentials:introspect` key lives only in
  mail-service's runtime deploy env; revocation lag ≤ 60 s.

## Specialist input used
Reconciled choices (D-n are referenced above):

- **D-1 Dependency shape — shared base class, sibling of `RequireAppCredential`** (all four consults wanted a path-less
  dependency; identity asked for a subclass so USR-41 covers it). A real subclass whose `__call__` drops `key` fails
  `mypy --strict` (incompatible override). A common base `AppCredentialAuth` with the shared `_authenticate` gives the
  same result: USR-41 puts its pre-check in `_authenticate` and covers both routes; the registry test switches to
  `isinstance(call, AppCredentialAuth)`. USR-45 does **not** implement the USR-41 pre-check itself (security OQ6
  rejected: R7, it is USR-41's scope and USR-41 is P1 next in line); follow-up note for USR-41 below.
- **D-2 Downgrade — delete, not refuse** (DB, identity, API-delete vs ticket "refuses or documents"): precedent USR-29 /
  ADM-042; refusing would make `alembic downgrade` fail mid-rollback; deletion acts as revocation; production Alembic
  is Ming's step only. Documented in docstring and ADR.
- **D-3 `key_id` in the response — no** (API yes; security, identity no): mail-service §6.3 fixes `{active, app_key,
  scope}`; mail-service can parse the public `key_id` from the token itself; adding it later is non-breaking.
- **D-4 Target `last_used_at` — yes, throttled 60 s, only on `active: true`** (unanimous).
- **D-5 Rate-limit defaults — per IP 600/60 s, per key 600/60 s, failed-auth 20/60 s** (API 600/300; identity
  600/600/20; security 240/120/10). Mirrors the `usage_key` (600) and `usage_auth_failed` (20) precedents; per-IP ≥
  per-key because mail-service is one IP; high limits so a garbage flood against mail-service does not lock out
  legitimate cache misses (identity/security DoS risk). Config-only, reversible.
- **D-6 `mail-service` app limited to `credentials:introspect` — no** (security R5/OQ2 rejected): mail-service needs a
  `releases` key for its release-log job (MAIL-014, `work/tickets/ADM-066/ticket.md:42`), and the ticket does not ask
  for it. Only `credentials:introspect` is app-restricted.
- **D-7 Refusal reason — `scope_not_allowed_for_app`** (security; vs `scope_reserved`, `scope_app_not_allowed`):
  self-explanatory for admin-pan; same 409 `conflict` shape as the "existing refusal error"; `admin` keeps `admin_app`
  (checked first). `scope_not_available` not reused: it means "not issuable yet" (`limits:write`).
- **D-8 Caller app check at every call — yes** (DB OQ3, identity R1): the fixed `MAIL_SERVICE_APP_KEY` goes into the
  existing mismatch check, so a row somehow created for another app still fails.
- **D-9 Separate side-effect-free subject check** (all four): never `authenticate` for the subject token; shared
  `_lookup` helper (security divergence risk) instead of copy-paste.
- **D-10 Audit** (all four): no success row; new action `app_credential.introspected` for denied caller rows only
  (name from identity/API; DB's `…_INTROSPECT_DENIED` rejected — outcome already says denied).
- **D-11 Failure bucket** (API, identity, DB): own `credential_introspect_auth_failed`, so usage traffic and
  introspection never throttle each other; `active: false` never counts.
- **D-12 Body** (security R6, API R-3): `read_json_body` after auth, 1 KiB cap; no `max_length` on `token` — any string
  inside the cap is `active: false` (`parse_credential` caps at 128), so the "never says why" rule holds; 422 only for
  missing/non-string/extra fields.
- **D-13 Dummy hash compare for unknown `key_id` — rejected** (DB R4): `key_id` is public by design (ADR-0016 §3) and
  the secret is compared in constant time (security F8/Risk 2 agree); not worth diverging from `authenticate`.
- **D-14 Model/DB CHECK drift test — adopted** (DB R1): cheap, guards a gap `alembic check` cannot see.
- **D-15 Network allowlist for the route — rejected** for v1 (security OQ5), recorded in the ADR.
- **D-16 R9 exception in CLAUDE.md** (API, identity) — adopted, added to the file list.
- Consumer contract (identity R11, security R4, API R-8): in `docs/consumers.md` + follow-up, no code here; negative
  cache 60 s (security) rather than 10 s (identity), symmetric with the positive cache and only affects recovery after
  re-enabling an app.

## Assumptions
- The `mail-service` app row does not need to exist for this ticket; issuance only compares `app.key`. Tests create it
  with `make_app(db_session, "mail-service")` (key fits `APP_KEY_RE` and `String(32)`).
- `AuditAction` needs no migration (action format CHECK accepts `app_credential.introspected`, per identity consult);
  implementer confirms no test enumerates every `AuditAction` value.
- `.env.example` could not be read in this session (deny rule); implementer adds the 6 names next to the `USAGE_*`
  block, names only.
- Size: about 300 changed lines of product code + migration, about 450 of tests and about 200 of docs. Above the ~400
  guide, but the ticket records Ming's choice to keep it as one M ticket (shared migration and ADR); no split.
- **Hotspots:** `CLAUDE.md` is also edited by ADM-063 (DONE, PR open) and `docs/spec-v1.md` by ADM-063, ADM-064,
  ADM-065, USR-44 (all DONE, PRs open) — expect a rebase on merge. `app/modules/app_credentials/deps.py` is the target
  of USR-41 (BACKLOG, P1): after this merges, USR-41 must place its pre-check in `AppCredentialAuth._authenticate`
  (follow-up below).
- Follow-ups (to be filed by the orchestrator, R7): (a) USR-41 Handoff note per the hotspot above; (b) debt issue for
  mail-service MAIL-006: negative cache, bounded stale-on-error, non-200 → `auth_unavailable`, local format check;
  (c) admin-pan: two new scope values in the issuance dropdown and enum tolerance; (d) `work/ming-todo.md`: register
  `mail-service` (closed, no origins/roles), issue keys; (e) note that `deploy-mail-service.yml` reporting is ADM-066's.

## Blocking questions
The plan proceeds with these defaults (Status READY); Ming answers them at the plan-approval gate.

1. **Spec scope: org-admin-api serves introspection of another service's credentials, and the `admin` app may hold
   `mail:send`** (new spec §5.8 bullet + ADR-0031 amending ADR-0021 §11 / ADR-0022 §1). *Why Ming:* the spec is the
   source of truth and has no section for this; it widens R3 class 4. *Default:* yes, as the ticket and mail-service
   §6.3 describe.
2. **Contract obligation on mail-service: bounded stale-on-error (15 min) plus a 60 s negative cache**, written in
   `docs/consumers.md` and raised as a MAIL-006 follow-up. *Why Ming:* it tightens mail-service §6.3 ("cached keys keep
   working" with no bound), a cross-repo spec change; without a bound, a flood that exhausts the introspection limits
   keeps revoked keys working for as long as it lasts. *Default:* yes, 15 min max stale, 60 s negative cache.

## Split proposal
None (see Assumptions on size).
