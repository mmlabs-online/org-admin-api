**ADM-063 consult (api)**

**Findings**
- The only central `Cache-Control` default is `app/core/cors.py:119-120`, inside `DynamicCORSMiddleware.send_wrapper`. It only adds `no-store` when the header is missing. It is not a safe place for the guarantee, for three reasons:
  - It only runs for in-scope requests. The first instance covers `/api/v1/auth/`. The second covers Bearer admin routes via `BearerRouteMatcher`. Health, JWKS, the role catalog, machine-credential routes, `/docs` and unmatched 404s skip it.
  - It does not touch preflights. `_preflight` (cors.py:125-146) builds its own 204 and never runs the wrapper.
  - It never normalises an existing value: a handler's `no-store` stays as is.
- Middleware order in `app/main.py:65-85`, innermost to outermost: `UnhandledErrorMiddleware`, CORS(auth), CORS(admin), `RequestIdMiddleware`.
  - `AppError`, 422 and HTTP error handlers run in Starlette's `ExceptionMiddleware`, which sits inside all user middleware. So their responses already pass through anything added at the app level.
  - The catch-all 500 is built in `UnhandledErrorMiddleware` and also passes outward through everything.
- Routes that set `Cache-Control` themselves:
  - Many routers set `no-store`: auth, bug reports, orgs, rbac, users, usage, credentials, join requests, stats and others.
  - The audit export sets `no-store` and declares it in OpenAPI at `audit/router.py:100/118`.
  - `rbac/catalog_router.py:35` sets `no-cache` with an ETag.
  - `tokens/jwks_router.py:31` sets `public, max-age=300`.
  - Attachment content sets none, so it falls through to the central default (only on Bearer routes today).
- `parse_if_match` (`app/core/etag.py:73-75`) returns `None` for any blank header, because `if not header.strip(): return None` runs after `",".join(values or [])`.
  - An `[""]` or `[" , "]` header is therefore treated as absent.
  - An unparseable non-blank entry already ends as `IfMatch(versions=frozenset())`, which gives a 412 in every service.
- 412 documentation today:
  - `require_permission(..., errors={412: text})` (`app/modules/admin_auth/deps.py:127-130`) writes `{"description": ...}` only, with no headers.
  - The five `_with_etag` helpers (bug_reports, entitlements, organizations, rbac, usage) add the `ETag` header to 200/201 only.
  - Five routers declare 412: bug reports (`router.py:187`), entitlements (`router.py:102`), organizations (`router.py:132`), rbac role permissions (`router.py:432`) and usage metrics (`router.py:122`). The ticket's AC lists four resources and leaves out usage metrics.
- There is no snapshot file. The "snapshot" is the assertions in `tests/test_openapi_contract.py:533-586`. They check the 412 schema and the 200 `ETag` header, but not a 412 `ETag` header.

**Recommendations**
1. **A new pure-ASGI `CacheControlMiddleware` in `app/core/`, not an extension of CORS.**
   - Wrap `http.response.start` with `MutableHeaders`.
   - Register it after the two CORS middlewares and before `RequestIdMiddleware`, so it sits outside both CORS instances. The CORS preflight 204, handler errors and the 500 envelope then all pass through it.
   - It should run on every http scope regardless of path. This covers the scope 1 and AC 2 cases: the list, 404, 422, preflight, attachment content and the role catalog.
   - Rule:
     - If the header is missing, set `no-store, no-transform`.
     - Otherwise join `getlist("cache-control")` and split on commas. If a case-insensitive `no-transform` token is already present, leave it. If not, append `, no-transform`.
     - `no-store` becomes `no-store, no-transform`. `no-cache` becomes `no-cache, no-transform`. `public, max-age=300` becomes `public, max-age=300, no-transform`.
   - Remove the `no-store` default from `cors.py:119-120` so there is one owner, and update the CORS tests that assert it. Leaving it is harmless, because the new middleware appends `no-transform` to it, but it is two places for one rule.
   - Do not touch the ~30 router `response.headers["Cache-Control"] = ...` lines.
   - This fits R1, since it is HTTP-only. It is an `app/core/` change, which is a High path, so plan approval applies.
2. **Keep `no-cache` on the role catalog and only add `no-transform`.** This is what rule 1 gives, and it keeps D17 app caching and the 304 path. Add `no-transform` to the documented `Cache-Control` header text on the audit export. A 304 passes through the same middleware, so it gets the header too.
3. **Blank `If-Match`: answer 412, not 428.**
   - 428 means a precondition is required, and `If-Match` stays optional here. A present header that matches nothing is a failed precondition. 412 is already the behaviour for malformed or weak tags, and it is in R6 and the spec.
   - A 428 would be a new status code, and R6 would have to list it.
   - Implementation: change the early return to `if not values: return None`, and drop the `.strip()` return. `[""]`, `[" "]`, `[",,"]` and `[" , "]` then fall through to the loop and become `IfMatch(versions=frozenset())`. The five services need no change.
   - Confirm in a test that FastAPI delivers an empty `If-Match: ""` as `[""]` and not `None`. This is the one thing that could silently defeat the fix.
   - Update `IF_MATCH_DESCRIPTION` ("blank value gives 412") and the ADM-024 spec note.
4. **Document `ETag` on 412 in one place.** In `require_permission`'s `errors` loop, when `code == 412`, set `responses[412] = {"description": d, "headers": {"ETag": ETAG_RESPONSE_HEADER}}`. This covers all five routers without editing their helpers.
   - Add an OpenAPI test that walks every operation with a `412` response and asserts the `ETag` header. Walking all operations also catches usage metrics.
   - Keep the existing 200 `ETag` assertions.
   - Importing `app.core.etag` from `admin_auth/deps.py` is fine.
5. **Tests.**
   - A middleware unit test on the header matrix: missing, `no-store`, `no-cache`, `public, max-age=300`, an existing `no-transform`, and a multi-value header.
   - API tests on a preflight, a 404, a 422, the 500 envelope, the role catalog, health, JWKS and attachment content.
   - Blank `If-Match` on bug report and organization PATCH, at minimum, plus the usage metric and role PUT since all five share the parser.
   - Check that `ETag` still matches `^"[0-9]+"$` on those responses.

**Risks**
- The blank `If-Match` change is a tightening, which the table in R9 and the compatibility rules call breaking. It is defensible because it closes a fail-open gap and no consumer is known, and it needs the owner's explicit approval in the plan. The spec note and changelog should call it out.
- Middleware order mistakes are the main regression risk: if the new middleware sits inside the CORS instances, preflights are missed. The preflight test guards this.
- `no-transform` on JWKS and health is harmless. It disables Cloudflare compression for the whole API, as the ticket accepts.
- Streaming and attachment responses are safe, because only the start message is modified. Do not buffer.
- The admin-pan 412 handler can now read `ETag` on 412 only if CORS exposes it. `ADMIN_POLICY.expose_headers` already includes it.

**Open questions**
- Should the AC and tests also cover the usage metrics PATCH, the fifth ETag resource? I recommend yes.
- Remove the CORS `no-store` default (recommended), or leave it as a harmless duplicate?
- Does Ming accept the tightening as non-breaking for R9, with a spec note?

Files: `app/core/cors.py`, `app/core/etag.py`, `app/main.py`, `app/modules/admin_auth/deps.py`, `app/modules/rbac/catalog_router.py`, `tests/test_openapi_contract.py`.
