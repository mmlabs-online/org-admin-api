## Findings

Compatibility class: the change is additive. It adds a new endpoint, two new scope enum values and a new CHECK value, and does not touch existing routes or the error envelope. The traps are in the plumbing, not in the contract.

**Consumer contract (mail-service, read-only)**
- `/home/user/mail-service/docs/spec-v1.md:14` (M5), `:65` (R3) and `:207-214` (§6.3) fix the contract:
  - `POST /api/v1/app-credentials/introspect {token}` returns `{active, app_key, scope}`.
  - mail-service caches the result for 60 s, so a revoked key works for at most 60 s.
  - If org-admin-api is down, cached keys keep working and unknown keys get `503 auth_unavailable`.
- `spec-v1.md:205`: mail-service readiness depends on introspection being reachable.
- `spec-v1.md:79-80`: mail-service applies its own per-IP limit before the introspection call.
- The path and body are fixed by the consumer, so keep `/api/v1/app-credentials/introspect`.

**Existing machinery vs. the ticket**
1. `RequireAppCredential.__call__` declares `key: str` (`app/modules/app_credentials/deps.py:51`), and `AppCredentialService.authenticate` requires `path_key` and rejects any other app with `AppCredentialMismatchError` (`service.py:163`, `:187-190`).
   - The introspect route has no `{key}` in its path, so FastAPI would turn `key` into a required query parameter. Every call would return 422 before auth.
   - The path-bound mismatch check also cannot express "caller must be the `mail-service` app".
   - You need a path-less variant of the dependency and of `authenticate`: authenticate, require scope `credentials:introspect`, and assert `app_key == "mail-service"` against a constant (like `ADMIN_APP_KEY`).
2. `RUNTIME_SCOPES` (`models.py:29-36`) drives the no-lock and throttled-touch path (`service.py:196-202`) and the guard at `deps.py:40-42`. Both new scopes belong in it.
3. The CHECK text in `models.py:46-49` must match the migration exactly (see `models.py:3-4`).
4. Issuance guards are in `service.py:123-128`:
   - The admin allow-list is `scope != RELEASES` → refuse. It needs `MAIL_SEND` added.
   - `limits:write` is refused at `:127`.
   - Both new refusals can reuse `_refusal` (409 with `details[].reason`), as the ticket's "existing refusal error" says.
5. The scope enum feeds `schemas.py:17,34`, so the issuance request body and the credential read model gain the two values automatically (an additive enum value).
6. `parse_credential` accepts only `mmak_<16 hex>_<43 chars>` (`codec.py:10-12`). A deployer `mmdk_` token is therefore "malformed" and falls into `active:false` naturally.
7. `authenticate` raises distinct outcomes for the target token: `_reject` (401), `AppCredentialAppDisabledError` and scope errors (`service.py:165-195`). Reusing it for the probed token would leak the reason.
   - `_reject` logs `key_id` at info for every failure (`service.py:40-43`). That would be noisy on a hot oracle endpoint.
   - Introspection needs its own service method that reuses `parse_credential`, `repo.get_with_app`, `hmac.compare_digest` and `secret_hash`, and collapses every failure to `active:false`.
8. Rate limiting:
   - Per-IP before auth needs a new `Scope` entry in `_LIMITS` (`app/core/rate_limit.py:~100-145`) plus settings in `app/core/config.py`.
   - Per-key after auth needs a `SubjectScope` Literal and `_SUBJECT_LIMITS` entry (`rate_limit.py:166-173`), called through `enforce_subject_limit`.
   - USR-41's failed-auth limit hooks in through `failed_auth_scope` (`deps.py:68-71`) and counts only caller auth failures (401/403). An `active:false` answer is a 200, so it is never counted. Ordering is safe.
   - `rate_limit.py`, `config.py` and `.env.example` are all High paths (`loop.config.md:46-50`), consistent with the plan gate.
9. Registry tests (`tests/test_route_auth_classes.py:73-83`) map route to accepted scopes.
   - The generic tests (`:507-546`) expect: 401 with `WWW-Authenticate: Bearer realm="app"`, no CORS, and an admin JWT → 401.
   - The OpenAPI test (`:376-379`) expects `appCredential` security and both 401 and 403 in `responses`.
   - A path-less route fits these if `_fill` and the registry do not assume `{key}`; verify at PLAN.
10. R9 (`CLAUDE.md:61`) lists verb and sub-document exceptions to "plural noun, 201". `POST /api/v1/app-credentials/introspect` answering 200 needs the same treatment, with precedent in D43 (`users/search`) and D36 (`usage/consume`).
11. `AppCredential.last_used_at` is touched only inside `authenticate` (`service.py:199`). A `mail:send` key is accepted on no route, so it would never be touched and staff would always see `last_used_at = NULL` (rotation blind spot).
12. ADM-066 (`work/tickets/ADM-066/ticket.md:36`) already refers to an app key `mail-service`, so that app row may already exist or be planned; check before assuming "register it" is Ming's step.

## Recommendations

- **R-1, AC1/AC3: path-less dependency.** Add `IntrospectCredentialDep` (e.g. `RequireIntrospectCaller`) rather than parameterising the current class with an optional `key`. Order: 401s, disabled app, scope `credentials:introspect` (403 `app_credential_scope`), app key equals the `mail-service` constant. Runtime scope, no lock, `lock=False` semantics. Keep realm `app` and `failed_auth_scope="usage_auth_failed"` or a new sibling scope for the caller's own failures.
- **R-2, AC1: issuance.** In `issue()`:
  - Allow `RELEASES` and `MAIL_SEND` for `admin`; update the `admin_app` message text, which currently says "no credentials".
  - Refuse `credentials:introspect` unless `app.key == "mail-service"` (new reason, e.g. `scope_app_not_allowed`).
  - Also verify the app key at introspection time (defense in depth).
  - ADR note: this amends ADR-0021 §1/§11 and ADR-0022 §1; app keys are immutable (R9), so a hard-coded constant is safe.
- **R-3, AC2: introspect semantics.** Request model `{"token": str}`. Use `extra="forbid"` and a generous `max_length` (e.g. 1024).
  - A missing or oversize body is the caller's bug and may return 422.
  - Any string of valid size that is not an active `mail:send` key returns `200 {"active": false}`.
  - `active:true` returns `app_key`, `scope`.
  - Recommend also returning the non-secret `key_id`: additive, and it lets mail-service key its per-key rate limit and logs without holding the token. This is not in the consumer spec, so it is an open question.
  - Response models use `response_model_exclude_none` so `{"active": false}` carries no null fields.
  - Header `Cache-Control: no-store`. `Content-Type` stays JSON.
- **R-4, last_used_at.** On `active:true` only, call `touch_last_used_throttled(row.id, interval_seconds=60)` (the same conditional UPDATE as `service.py:199`). One write per key per minute at most, and mail-service's 60 s cache bounds the call rate anyway. This restores rotation visibility and does not touch anything for inactive tokens.
- **R-5, audit and logging.**
  - Success: no audit row (the ticket's choice; I concur, since `last_used_at` plus the throttled touch provide usage evidence).
  - Caller denied (403 scope/mismatch): `_denied` via a new `AuditAction`, as for other class-4 routes. 401s have no actor and are not audited, as today.
  - Introspected-token failures are not audited. Log at most an aggregate reason without the token (a `key_id` is acceptable only when parsed; it is non-secret).
  - Add the `fake key never appears in logs/audit/errors` assertion (AC4) using caplog plus an audit-table query.
- **R-6, rate limits (AC4).**
  - Per-IP before auth and per-key after auth, both configurable. Propose defaults far above the expected volume: mail-service makes at most one call per distinct key per 60 s, plus readiness probes.
  - Test both through `Retry-After`.
  - Because mail-service sits behind its own per-IP limit, org-admin-api limits should only trip on abuse.
- **R-7, migration (AC5).** One migration replaces `scope_valid` with 8 values (drop and recreate the CHECK, hand-written, since Alembic does not compare CHECKs). `downgrade()` must raise a clear error if any row holds `mail:send` or `credentials:introspect`, not silently delete credentials. Test the round trip.
- **R-8, tests/docs (AC3/AC6).**
  - Add the route to `APP_CREDENTIAL` as `{"credentials:introspect"}`.
  - Add a test that every other `{key}` route rejects `mail:send` and `credentials:introspect` with 403 `app_credential_scope`.
  - Update `CLAUDE.md:55` (R3 class 4 scopes list), `CLAUDE.md:61` (R9 exception) and R6 if needed.
  - `docs/consumers.md` must specify what mail-service does with non-200 answers: 401/403/429/5xx are not answers and must never be cached as `active:false` (map to `503 auth_unavailable`; honour `Retry-After`). Negative-cache `active:false` briefly (10-30 s) and pre-check the `mmak_` format locally to blunt garbage floods.
  - ADR needs: scope list, admin-app amendment, oracle limits, audit choice.
- **R-9, follow-ups (R7).** Create debt for admin-pan (new scopes in the issuance dropdown, enum tolerance) and a note that `mail-service` app registration plus key issuance remain Ming's step.

## Risks

- **Oracle / DoS coupling.** The oracle is bounded to `mail:send` keys and one caller. A tight org-admin-api per-key limit could make mail-service return 503 for all callers during a garbage-token flood against its public port. Keep org-admin-api limits high and rely on mail-service's own limit and negative cache.
- **422 trap (finding 1).** Without the path-less dependency, the endpoint silently 422s on every call.
- **Timing side channel.** An unknown `key_id` returns early, before the hash compare, while a known `key_id` costs a compare. This leaks only the existence of a key_id (16 hex bits of entropy, non-secret). Low risk. Optionally do a dummy compare for symmetry.
- **Revocation lag.** Up to 60 s (mail-service cache) plus an in-flight request; accepted by both sides (`spec-v1.md:213`, ADR-0022 §3).
- **Single credential gate.** A leaked `credentials:introspect` key lets its holder test `mail:send` keys, but the holder cannot send mail. It is revocable at once and limited to 2 active keys.
- **Enum growth in API responses.** Consumers that hard-code the scope enum (admin-pan) may break on the new values in credential listings. Compatibility rule: safe only if clients tolerate unknowns; flag it.
- **High path scope.** `app/core/rate_limit.py`, `app/core/config.py` and `.env.example` changes are High and never agent-merged. The plan must list them.

## Open questions

1. Return `key_id` in the `active:true` body? Default: yes, as an additive, non-secret field. Fine to drop if mail-service objects.
2. Does the `mail-service` app row already exist (ADM-066 mentions the key)? Default: assume it will exist before issuance; the issuance guard only checks the key string, not that the app is registered. Ming confirms at the gate.
3. Does a successful introspection touch `last_used_at` (throttled, 60 s)? Default: yes (R-4), for rotation visibility.
4. Rate-limit numbers. Default: per-IP 600/min and per-key 300/min (settings with those defaults), to be revised against mail-service's expected key count.
5. Oversize or missing `token`: 422 or `active:false`? Default: 422 only for a missing field or more than 1024 chars; every shorter string gets `active:false`.
6. Should `credentials:introspect` also be accepted to introspect itself, or other `credentials:introspect` keys? Default: no; it returns `active:false` like every other non-`mail:send` token.
7. Denied-call `AuditAction` name and `scope_not_available` vs a new reason for the app-restricted scope. Default: new reason `scope_app_not_allowed`, new action `APP_CREDENTIAL_INTROSPECTED`.
8. Failed-auth bucket for the caller: reuse `usage_auth_failed` or add a sibling scope? Default: add a sibling scope (`introspect_auth_failed`) so usage traffic cannot throttle mail introspection, and vice versa.

Files read: `/home/user/org-admin-api/CLAUDE.md`, `.claude/loop.config.md`, `work/tickets/USR-45/ticket.md`, `app/modules/app_credentials/{models,deps,service}.py`, `app/modules/app_credentials/codec.py` (regex only), `app/core/rate_limit.py`, `tests/test_route_auth_classes.py`, `docs/adr/0022-usage-key-scopes.md`, `/home/user/mail-service/docs/spec-v1.md`.
