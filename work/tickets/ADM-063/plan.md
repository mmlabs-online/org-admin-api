Status: READY

# Plan — ADM-063: Keep ETags strong behind Cloudflare: send Cache-Control no-transform, and tighten If-Match

Gate: **plan-approval** (High paths: `app/core/**`, `app/main.py` wiring of core middleware). Ming confirms the
decisions in "Decisions for Ming" below when approving. None of them blocks the design: each has a recommended
default, and the plan is written with that default.

## Decisions for Ming (confirm on approval)
| # | Decision | Plan default | Why |
|---|---|---|---|
| D-a | Status for a present-but-blank `If-Match` | **412 `precondition_failed`** (with current `ETag`), not 428 | 412 is already in R6 and the ADM-024 spec note, and malformed or weak tags already give 412. 428 means "precondition required", but `If-Match` stays optional. 428 would also add a new code to R6. |
| D-b | Role catalog `GET /api/v1/apps/{key}/roles` | **Keep `no-cache`**, add only `no-transform` → `no-cache, no-transform` | D17 app caches and the 304 path keep working. Forcing `no-store` would defeat them. |
| D-c | JWKS `/.well-known/jwks.json` | **Keep `public, max-age=300`**, add only `no-transform` → `public, max-age=300, no-transform` | App JWKS clients rely on the 5-minute cache. No PII. |
| D-d | Usage metrics PATCH (`/api/v1/apps/{key}/usage-metrics/{metric_id}`, `usage/router.py:113-138`), the fifth ETag resource | **Include it** in the ACs and tests | It uses the same `parse_if_match` and `PreconditionFailedError`. Both consults recommend including it. admin-pan PAN-044 may want it too, which is Ming's call. |
| D-e | `no-store` default in `DynamicCORSMiddleware` (`cors.py:119-120`) | **Remove it**. The new middleware is the only owner of the default. | Keeps one place for the rule. Keeping it would be harmless but would duplicate the rule. |
| D-f | Blank `If-Match` tightening vs R9 ("no breaking changes inside v1") | **Accept as a non-breaking fix** of a fail-open gap, recorded in the spec note | Only `""` and whitespace-only values change, from unconditional to 412. `" , "` and `",,"` already give 412 today (see Scope summary). No known client sends a blank `If-Match`. |

Out of scope: the `main` release (M-13, Ming's step; agents never push `release/*`), any Cloudflare change, admin-pan.

## Scope summary
- Ticket scope items 1–3 (ticket.md "Scope").
- `docs/spec-v1.md:41` (and the identical text at `:72`): "> 2026-11-19 (ADM-024, owner): GET/PATCH (and POST 201) return a strong ETag derived from updated_at; PATCH accepts optional If-Match (strong comparison, * = any) and answers 412 precondition_failed with the current ETag when stale, changing nothing; without If-Match behaviour is unchanged. 412 joins the error codes (R6)."
- `docs/spec-v1.md:60` (USR-24): the role-permissions PUT "accepts optional If-Match with the ADM-024 rules (412 precondition_failed with the current ETag, nothing changed)".
- CLAUDE.md R6 (412 is in the code list), R9 (no breaking changes inside v1; see D-f), R11 (identity responses must not be cached; the new middleware keeps `no-store` as the default).
- Ticket decision: no Cloudflare dashboard rule. The fix lives in the API.

Verified current behaviour:
- `app/core/etag.py:73-75`: `header = ",".join(values or []); if not header.strip(): return None`. So `[""]` and `["  "]` count as absent. `[" , "]` and `[",,"]` already reach the loop and return `IfMatch()` (412). `tests/test_etag.py:73-75` currently asserts that `[""]` and `["  "]` are absent.
- `app/core/cors.py:119-120`: `no-store` is added only when the header is missing, and only on the two CORS scopes. Preflights (`_preflight`, `cors.py:125-146`) and out-of-scope routes (health, JWKS, role catalog, machine-credential routes, unknown-path 404) get no default.
- `app/main.py:65-85`: middleware is added innermost first: `UnhandledErrorMiddleware` → CORS(auth) → CORS(admin) → `RequestIdMiddleware`.
- 412 is produced only by `PreconditionFailedError` (`app/core/errors.py:163-173`, always sets `ETag`). Five routers declare 412 via `require_permission(errors={412: …})`: bug_reports `router.py:187`, entitlements `router.py:102`, organizations `router.py:46/132`, rbac `router.py:432`, usage `router.py:122`. None of these declares `ETag` on 412.
- `app/core/openapi.py:25-43` `_postprocess` already rewrites every 4xx/5xx response (envelope content and `X-Request-ID` header). This is the single place to add `ETag` to every 412.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | GET and PATCH/PUT on each ETag resource (bug report, organization, entitlement, role permissions, usage metric — D-d) answer with `Cache-Control` containing both `no-store` and `no-transform`, and a strong `ETag` matching `^"[0-9]+"$` | `tests/test_cache_control.py::test_etag_resources_no_store_no_transform` (parametrised over the 5 resources, GET + PATCH/PUT): asserts `cache-control == "no-store, no-transform"` and `re.fullmatch(r'"[0-9]+"', etag)`. Role permissions: the GET is `GET /api/v1/apps/{key}/role-definitions/{role_id}`. |
| 2 | Responses without an ETag (a list, a 404, a 422, a CORS preflight on each scope, attachment content, a machine-credential response, the ADM-048 500) also carry `no-transform`. Handlers' own `no-store` → `no-store, no-transform`. Role catalog → `no-cache, no-transform`; JWKS → `public, max-age=300, no-transform` (D-b, D-c) | `tests/test_cache_control.py` API tests listed below, plus the updated assertions in existing tests (`== "no-store, no-transform"`) |
| 3 | `If-Match: ""` and `If-Match: " , "` on a PATCH → 412 `precondition_failed` with the current `ETag`, nothing changed. No `If-Match` → unconditional. Weak tag → 412. `*` → succeeds | Unit: `tests/test_etag.py::test_parse_if_match_blank_fails`. API: `tests/test_cache_control.py::test_blank_if_match_412` (bug report, organization, entitlement, usage metric PATCH and role permissions PUT; asserts status, `error.code`, `ETag` header equals the GET's ETag, and a follow-up GET shows the row unchanged). Existing absent/weak/`*` tests in `test_organizations.py`, `test_bug_reports_staff_api.py` and `test_entitlements_api.py` stay green. |
| 4 | OpenAPI shows the `ETag` header under every 412 response | `tests/test_openapi_contract.py::test_every_412_declares_etag` walks all operations. It asserts at least 5 operations have a 412, and every one of them has `headers.ETag`. |
| 5 | `make check` green. The spec note for ADM-024 records the blank-`If-Match` rule and the `no-transform` policy | `make check`; diff of `docs/spec-v1.md` shows the new dated note under §5.1 |

## Ming verification after merge
- After deploy, through Cloudflare:
  `curl -s -D - -o /dev/null -H 'Accept-Encoding: gzip, br' -H 'Authorization: Bearer <staff token>' https://api.mmlabs.online/api/v1/bug-reports/<id>`
  should show no `content-encoding`, `cache-control: no-store, no-transform` and `etag: "<digits>"` (no `W/`). Record the result under Handoff.
- In admin-pan, "Mark done" on a bug report is enabled and saves.
- Not part of this ticket: release `main` (M-13).

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/cache_control.py` (new) | Pure function `ensure_no_transform(values: list[str]) -> str \| None` and pure-ASGI `CacheControlMiddleware` | Scope 1: one place guarantees `no-transform` | **Yes** (`app/core/**`) |
| `app/main.py` (~line 84-85) | `app.add_middleware(CacheControlMiddleware)` **after** `RequestIdMiddleware`, so it is the outermost user middleware. Update the order comment. | It must cover preflights, handler errors and the ADM-048 500 | Yes (core wiring; reviewed with the gate) |
| `app/core/cors.py` | Delete lines 119-120 (the `no-store` default). In the module docstring, add one sentence saying `Cache-Control` is owned by `CacheControlMiddleware`. | D-e: one owner | **Yes** |
| `app/core/etag.py` | `parse_if_match`: `if not values: return None` replaces the `.strip()` early return. Update the docstring and `IF_MATCH_DESCRIPTION` ("Absent: unconditional. Present but blank: 412.") | Scope 2 | **Yes** |
| `app/core/openapi.py` (`_postprocess`, ~line 36-43) | For `code == "412"`: `response.setdefault("headers", {}).setdefault("ETag", copy.deepcopy(ETAG_RESPONSE_HEADER))` (import from `app.core.etag`) | Scope 3, in one place for every current and future 412 | **Yes** |
| `docs/spec-v1.md` (after line 41) | New note: `> 2026-12-02 (ADM-063, owner): a present but blank If-Match (empty, whitespace or commas only) is a failed precondition (412 precondition_failed), absent stays unconditional; every API response carries Cache-Control no-transform (default no-store, no-transform; only JWKS public, max-age=300 and the role catalog no-cache keep their own cacheable policy) so proxies never weaken the strong ETag.` | AC 5 | No |
| `tests/test_cache_control.py` (new) | Unit and API tests (see Tests) | AC 1-3 | No |
| `tests/test_etag.py` | Remove `[""]` and `["  "]` from `test_parse_if_match_absent` (line 73); add a blank test and a list-with-empty-element test | AC 3 | No |
| `tests/test_openapi_contract.py` | Add `test_every_412_declares_etag` | AC 4 | No |
| `tests/test_cors.py` (lines 212-216, 352) | Unit tests on bare `DynamicCORSMiddleware`: assert `"cache-control" not in resp.headers` (the CORS layer no longer adds it). `test_existing_cache_control_kept` (219-224, 356-360) stays as is. | D-e | No |
| Existing API tests asserting exact `Cache-Control` (mechanical: `"no-store"` → `"no-store, no-transform"`, `"no-cache"` → `"no-cache, no-transform"`, `"public, max-age=300"` → `"public, max-age=300, no-transform"`) | `test_admin_cors.py` (71, 261, 265, 340), `test_app_credentials_api.py`, `test_app_org_invitations.py`, `test_app_org_members.py`, `test_audit_logs_export.py`, `test_auth_accounts.py`, `test_auth_cors.py`, `test_auth_join.py`, `test_auth_login.py`, `test_auth_logout.py`, `test_auth_orgs.py`, `test_auth_profile.py`, `test_auth_token.py`, `test_bug_report_attachments_download.py`, `test_bug_report_attachments_upload.py`, `test_bug_reports_staff_api.py`, `test_bug_reports_submit.py`, `test_deployer_credentials_api.py`, `test_email_verification_api.py`, `test_invitations_accept.py`, `test_invitations_create.py`, `test_join_requests_api.py`, `test_join_requests_join.py`, `test_jwks.py`, `test_me_permissions.py`, `test_org_invitations_admin_api.py`, `test_org_member_remove.py`, `test_org_members_api.py`, `test_password_reset_api.py`, `test_rbac_role_holders_api.py`, `test_role_catalog_api.py`, `test_stats_api.py`, `test_unhandled_errors.py` (152), `test_usage_consume_api.py`, `test_usage_read_api.py`, `test_user_sessions_admin.py` (list from `grep -rn 'cache-control\|Cache-Control' tests/`) | Their expected value changes by design | No |

Not modified: all routers. Their hand-set `Cache-Control` lines (~35 sites) stay as they are and are normalised centrally. `app/modules/admin_auth/deps.py` (High path) is not touched, because the 412 header is added in `openapi.py` instead.

## Data model / migration
None.

## API contract
No new endpoints. Behaviour changes:
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| any | every route, incl. CORS preflights and error responses | — | `Cache-Control` always contains `no-transform`. When the handler sets none, the value is `no-store, no-transform`. | unchanged | unchanged |
| PATCH | `/api/v1/bug-reports/{report_id}`, `/api/v1/organizations/{org_id}`, `/api/v1/organizations/{org_id}/entitlements/{entitlement_id}`, `/api/v1/apps/{key}/usage-metrics/{metric_id}` | `If-Match` present but blank | 412 `precondition_failed` + current `ETag` (previously unconditional) | 412 | unchanged |
| PUT | `/api/v1/apps/{key}/roles/{role_id}/permissions` | same | same | 412 | unchanged |
| — | OpenAPI | — | every `412` response declares the `ETag` header | — | — |

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_cache_control.py › test_ensure_no_transform_matrix` (parametrised, pure function) | `[]` → `no-store, no-transform`. `[""]` → `no-store, no-transform`. `["no-store"]` → `no-store, no-transform`. `["no-cache"]` → `no-cache, no-transform`. `["public, max-age=300"]` → `public, max-age=300, no-transform`. `["no-store, no-transform"]` and `["No-Transform"]` → unchanged (`None`, no rewrite). `["private", "max-age=5"]` (two header lines) → `private, max-age=5, no-transform`. Never a duplicate `no-transform`. |
| `… › test_middleware_single_header_line` | Bare middleware around a fake ASGI app that sends two `cache-control` lines: the result has exactly one line |
| `… › test_middleware_streaming_untouched` | Fake app sends start + two body chunks (`more_body=True`): body bytes and chunk count are unchanged, and only the start message is rewritten |
| `… › test_middleware_non_http_passthrough` | `lifespan` / `websocket` scopes pass through unchanged |
| `… › test_etag_resources_no_store_no_transform` (API, parametrised ×5, GET + PATCH/PUT) | AC 1 |
| `… › test_list_404_422_no_transform` | `GET /api/v1/organizations` (list), unknown org 404, invalid body 422, unknown path 404 (`/nope`): all `no-store, no-transform` |
| `… › test_preflight_no_transform` (identity scope `/api/v1/auth/login` and admin scope `/api/v1/organizations`) | Preflights covered (middleware order) |
| `… › test_unhandled_500_no_transform` | ADM-048 500 via `make_strict_app` on a route outside the CORS scopes (e.g. `/health` patched to raise, or the pattern in `tests/test_unhandled_errors.py`) |
| `… › test_cacheable_routes_keep_policy` | Role catalog 200 and 304 → `no-cache, no-transform`. JWKS 200 and 304 → `public, max-age=300, no-transform`. Health → `no-store, no-transform`. |
| `… › test_attachment_content_no_transform` | Attachment content 200 and 404 (and 503 if the existing fake storage in `test_bug_report_attachments_download.py` supports it) → `no-store, no-transform` |
| `… › test_machine_credential_route_no_transform` | One `mmak_` route response (e.g. usage read, reusing helpers from `test_usage_read_api.py`) |
| `… › test_blank_if_match_412` (parametrised: `""`, `" , "`, `" "` × bug report, organization, entitlement, usage metric PATCH, role permissions PUT) | AC 3: 412, `error.code == "precondition_failed"`, `ETag` equals the earlier GET's `ETag`, row unchanged on re-GET. It also proves FastAPI delivers an empty header as `[""]`, not `None`. If the test shows `None`, stop and record it in impl-log. |
| `… › test_if_match_absent_star_weak_unchanged` (organization) | No header → 200; `*` → 200; `W/"<v>"` → 412 |
| `tests/test_etag.py › test_parse_if_match_blank_fails` (`[""]`, `["  "]`, `[" , "]`, `[",,"]`, `["", ""]`) | Each returns `IfMatch()` (not `None`) |
| `tests/test_etag.py › test_parse_if_match_absent` (now `None`, `[]` only) | Absent stays unconditional |
| `tests/test_etag.py › test_parse_if_match_empty_element_in_list` (`["", '"<v>"']`) | A valid tag next to an empty element still matches |
| `tests/test_openapi_contract.py › test_every_412_declares_etag` | AC 4: all 5 operations, and any future 412 |

## Approach
1. **`app/core/cache_control.py`**
   - `ensure_no_transform(values)`:
     - Join the values with `", "`.
     - If no non-empty directive remains after splitting on `,` and stripping, return `"no-store, no-transform"`.
     - If any directive equals `no-transform` (case-insensitive), return `None`, meaning leave the header untouched.
     - Otherwise return the joined original value + `", no-transform"`. Directives are never re-split into a new string, so quoted values are never altered.
   - `CacheControlMiddleware`, pure ASGI:
     - Non-`http` scopes pass through.
     - Wrap `send`. On `http.response.start` only, build `MutableHeaders(scope=message)`, compute `ensure_no_transform(out.getlist("cache-control"))`, and if it is not `None`, `del out["cache-control"]` and then `out["Cache-Control"] = value`.
     - Never buffer the body. Never strip a handler's directives.
2. **`app/main.py`**: add `app.add_middleware(CacheControlMiddleware)` right after `RequestIdMiddleware`, with the comment "Added after RequestId = outermost user middleware: CORS preflights, handler errors and the ADM-048 500 all pass through it". The resulting order, innermost to outermost: Unhandled → CORS(auth) → CORS(admin) → RequestId → CacheControl.
3. **`app/core/cors.py`**: remove lines 119-120 and amend the docstring (D-e).
4. **`app/core/etag.py`**: replace lines 73-75 with `if not values: return None` followed by `header = ",".join(values)`. Every blank value then falls through the loop to `IfMatch()`. The five services already answer 412 for `IfMatch(any=False, versions=frozenset())` (e.g. `organizations/service.py:79-81`), so no service changes. Update the docstring and `IF_MATCH_DESCRIPTION`.
5. **`app/core/openapi.py`**: in `_postprocess`, for `code == "412"`, add `ETag` via `setdefault` with a deep copy of `ETAG_RESPONSE_HEADER`. No router edits.
6. **Tests**: add the new tests, then update the existing exact assertions mechanically. Run `make check`.
7. **Spec**: add the dated note after `docs/spec-v1.md:41`.

How the rules are met:
- R1: the middleware deals with HTTP only.
- R5: nothing changes.
- R6: no new status code (D-a).
- R7: routers, follow-ups and Cloudflare stay out of the diff.
- R8: tests above, plus `make check`.
- R9: D-f.
- R11: the identity responses keep `no-store`, and now also on preflights.

Estimated diff: about 60 lines of app code, about 200 lines of new tests and about 70 one-line test updates. That fits one cycle.

## Specialist input used
- **api-platform-engineer**
  - Adopted: a separate pure-ASGI middleware, outside both CORS instances (rec. 1).
  - Adopted: remove the CORS `no-store` default (rec. 1, D-e).
  - Adopted: keep `no-cache` on the role catalog (rec. 2, D-b).
  - Adopted: 412 instead of 428, and the `if not values` fix (rec. 3, D-a).
  - Adopted: test that an empty header arrives as `[""]` (rec. 3).
  - Adopted: walk every 412 in OpenAPI (rec. 4).
  - Adopted: the header matrix tests (rec. 5).
  - Changed: rec. 4 put the 412 `ETag` header in `require_permission` (`app/modules/admin_auth/deps.py`, also a High path). The plan uses `app/core/openapi.py::_postprocess` instead. It already post-processes every error response, it covers any future 412, and it keeps auth code untouched. This is safe because 412 only comes from `PreconditionFailedError`, which always sets `ETag`.
  - Not done: rec. 2's suggestion to add `no-transform` text to the audit export's documented header. That entry has only a schema and no value text, so there is nothing to change.
- **security-architect**
  - Adopted: the middleware is the outermost user middleware and rewrites only the start message (R1).
  - Adopted: a single header line and no duplicates (R1).
  - Adopted: JWKS keeps `public, max-age=300` and gains `no-transform` (finding 4, D-c).
  - Adopted: the extra test targets (R3): preflight on each scope, a 500 outside the CORS scopes, an unknown-path 404, JWKS and catalog 304, attachment content, a machine-credential route.
  - Adopted: the blank `If-Match` unit tests, including `["", '"<v>"']` (R4).
  - Adopted: the fifth resource, usage metric (finding 6, D-d).
  - Adopted: R5's alternative ("have `install_openapi` add the header to every 412").
  - Adopted: R6, recorded in the spec note.
  - Not done, follow-up: R2, a route-registry test that allow-lists cacheable `Cache-Control` values. It is a good guardrail, but it is beyond the ticket's three scope items (R7).
  - Not done, follow-up: finding 3, a 500 raised inside a user middleware (e.g. a DB error in `AppOriginRegistry.is_allowed`) goes to Starlette's `ServerErrorMiddleware` without the envelope or headers. Fixing it means changing the ADM-048 design, which is outside this ticket.
  - Noted, no action: the risk that a proxy drops an empty `If-Match`. The client controls its own header.

## Assumptions
- 412 is raised only through `PreconditionFailedError` (checked: `grep 'PreconditionFailedError('` lists 7 sites in 5 services, and no other 412 source). So the OpenAPI header claim "every 412 carries `ETag`" is true.
- Disabling Cloudflare compression through `no-transform` is accepted (ticket Risks). No origin GZip is added (security consult: BREACH exposure on identity responses).
- Hotspots: the only other open ticket is ADM-007 (IN_PROGRESS, release/deploy pipeline). It is not expected to touch `app/main.py` or `app/core/**`. If it does, expect a rebase on `app/main.py`.
- The test-file list for the mechanical updates comes from a grep on 2026-12-02. The implementer lets `make check` find any missed assertion and fixes only `Cache-Control` expectations.

## Follow-ups (not in this diff)
- A route-registry test that allow-lists cacheable `Cache-Control` values (only JWKS and the role catalog) (security R2).
- A 500 raised inside a user middleware (CORS origin registry) escapes the ADM-048 envelope and the headers (security finding 3).

## Blocking questions
None. Decisions D-a to D-f are for Ming to confirm at plan approval. Each has a default.

## Split proposal
None.
