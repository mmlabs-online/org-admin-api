## ADM-063 security consult: Cache-Control no-transform and blank If-Match

The ticket's approach holds up. The middleware must be the outermost user middleware, and there are three gaps to fix (findings 2, 3 and 7).

### Findings

1. **Today `no-store` only reaches the two CORS scopes.** `DynamicCORSMiddleware` adds `no-store` only for requests it matches: `/api/v1/auth/*` and Bearer admin routes (`app/core/cors.py:119-120`).
   - Every other response has no `Cache-Control` at all: machine-credential routes (manifest, releases, deployment, usage, org-members), health, out-of-scope 404/405 envelopes, and the ADM-048 500 on those routes.
   - Some of these handlers set `no-store` themselves (`organizations/app_router.py:67,98`, `usage/app_router.py:62`). The rest rely on Cloudflare not caching JSON by default.
   - So a central middleware is also a real defence-in-depth gain for PII, not only an ETag fix.

2. **CORS preflights skip the existing default.** `_preflight` (`cors.py:125-146`) answers by itself and never runs `send_wrapper`, so preflights carry no `Cache-Control` today. The new middleware must sit outside both CORS middlewares to cover them.

3. **The current stack order** (`app/main.py:67-85`, innermost to outermost) is: ExceptionMiddleware (the `register_error_handlers` handlers) → `UnhandledErrorMiddleware` → auth CORS → admin CORS → `RequestIdMiddleware` → Starlette `ServerErrorMiddleware`.
   - A new middleware added after `RequestIdMiddleware` (outermost user middleware) covers the `AppError`, 422 and HTTPException handlers, the ADM-048 500, preflights and streamed attachments.
   - **What it does not cover:** an exception raised inside a user middleware. The likeliest one is a DB error in `AppOriginRegistry.is_allowed` during a CORS check. That goes to Starlette's `ServerErrorMiddleware`, which sends a plain-text 500 with no headers.
   - That body is a fixed string with no PII, so the risk is low. It is still a gap against "no response escapes", and also against ADM-048's envelope.

4. **Two routes legitimately keep a cacheable policy:**
   - JWKS (`tokens/jwks_router.py:31`): `public, max-age=300`. Apps' JWKS clients depend on it, so it must not become `no-store`. It should become `public, max-age=300, no-transform`, which also keeps its strong ETag and 304 path intact.
   - Role catalog (`rbac/catalog_router.py:35`): `no-cache`. Agree with the ticket: keep it and only add `no-transform`. It is public with no PII (D17), and 304 revalidation still works.
   - Every other handler that sets the header by hand sets `no-store`, about 35 sites, including the attachment headers at `bug_reports/router.py:208` and audit export.

5. **Blank `If-Match` today:** `parse_if_match` returns `None` (unconditional) when `header.strip()` is empty (`etag.py:73-75`). Only header values that are empty or whitespace-only reach this.
   - `" , "` and `",,"` already go through the loop to `IfMatch()` and get 412 today.
   - The fix is one line: return `IfMatch()` when `values` is non-empty but blank, and keep `None` only for `values is None or []`. Every service already answers 412 for `IfMatch()` with no versions and `any=False` (e.g. `organizations/service.py:79-81`), so no service change is needed.

6. **There is a fifth ETag resource.** The usage metric PATCH (`usage/router.py:122,138`) uses `parse_if_match` and `PreconditionFailedError`, but the ticket's acceptance criteria and test plan list only four resources.

7. **The 412 OpenAPI text is copied in five routers** (bug_reports, entitlements, organizations, rbac, usage), and none of them declares the `ETag` header.

### Recommendations

- **R1 — one middleware for the header (scope 1, `app/core/`, High path).** Add a pure-ASGI `CacheControlMiddleware` in `app/core/` and register it **after** `RequestIdMiddleware` so it is the outermost user middleware.
  - Rewrite only the `http.response.start` message, which keeps streaming working.
  - Read every `Cache-Control` header line with `getlist`, split the directives on `,`, and compare them case-insensitively.
  - Rules: header missing → `no-store, no-transform`. Header present → keep its directives, add `no-transform` once (never twice), then write it back as a single header line.
  - Remove the `no-store` default in `cors.py:119-120` so the policy lives in one place, and update the module docstring.
- **R2 — stop the cacheable exception from spreading (defence in depth).** Add a route registry test in the style of `tests/test_route_auth_classes.py`. It calls every route and asserts that any `Cache-Control` without `no-store` comes from an allow-listed route, which today means only JWKS (`public, max-age`) and the role catalog (`no-cache`).
  - This stops a future handler from putting `public` or `max-age` on a PII route.
  - The middleware should never strip a handler's value. Silent rewriting would hide that bug instead of failing a test.
- **R3 — tests for the header.** On top of the ticket's list, assert `no-transform` on:
  - a preflight on each CORS scope;
  - the ADM-048 500 on a route outside the CORS scopes (e.g. a machine-credential route);
  - an unknown path 404;
  - JWKS 200 and 304, and the role catalog 304;
  - attachment content, including its 404 and 503;
  - one machine-credential response.
- **R4 — blank `If-Match` (scope 2).** Agree with 412 rather than 428 (R6, R9).
  - The docstring and `IF_MATCH_DESCRIPTION` should say "absent: unconditional; present but blank: 412".
  - Unit tests: `[""]`, `[" "]`, `[" , "]`, `[",,"]` give `IfMatch()`; `None` and `[]` give `None`. Also test `["", '"<v>"']`: an empty element inside a list is valid list syntax, and the request must still match.
  - API tests should cover all **five** resources, or at least bug report and organization as the ticket says, plus usage metric because of finding 6.
- **R5 — 412 in OpenAPI (scope 3).** Move the 412 text into one shared constant or helper in `app/core/etag.py` that includes `headers: {"ETag": ETAG_RESPONSE_HEADER}`, and use it in all five routers.
  - Alternative: have `install_openapi` add the header to every 412 response.
  - The snapshot test should check all five operations.
- **R6 — record the decision.** Add a short entry to `work/decisions.md` or the spec's ADM-024 note: "API responses are `no-store, no-transform` by default; only JWKS and the role catalog are cacheable."

### Risks

- **Bigger responses:** `no-transform` turns off Cloudflare compression, so JSON is larger (audit export and large lists). This is acceptable for an admin API. Do not add a GZip middleware in the origin: Cloudflare can pass an origin-compressed body through, but compression does not solve the ETag problem and adds BREACH-style exposure on token-bearing identity responses.
- **Proxy may drop an empty `If-Match`:** Cloudflare or another proxy could strip an empty header before it arrives. The request then becomes unconditional, so the new 412 rule cannot be guaranteed end to end. This is low impact because the client controls its own header.
- **500s from inside a middleware** keep missing headers (finding 3). Track this as a follow-up (e.g. catch errors in the CORS registry path, or move the 500 catch-all outside it). It is not part of this ticket (R7).
- **Possible behaviour change for app clients:** if anything relied on missing `Cache-Control` on machine-credential routes for caching, it now gets `no-store`. That is intended; none are known.

### Open questions

1. Should the usage metric PATCH be added to the acceptance criteria and to admin-pan's PAN-044 list, since it is a fifth ETag resource?
2. Should `cors.py` drop its own `no-store` default (recommended, one source of truth), or keep it as a second layer? If it stays, the new middleware must not add a duplicate directive.
3. Should the middleware-500 gap be logged as a follow-up ticket now?

Files: app/main.py, app/core/cors.py, app/core/etag.py, app/core/errors.py, app/modules/tokens/jwks_router.py, app/modules/rbac/catalog_router.py, app/modules/usage/router.py, app/modules/bug_reports/router.py
