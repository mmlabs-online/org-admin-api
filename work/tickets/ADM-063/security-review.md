# Security review — ADM-063

## Attempt 1

**Verdict: PASS from security. No blockers.**

Scope: `git diff origin/main...HEAD` on `claude/focused-knuth-ydbjbf`. Read `app/core/cache_control.py`, `app/main.py`, `app/core/cors.py`, `app/core/etag.py`, `app/core/openapi.py`, `tests/test_cache_control.py`, `tests/test_etag.py`, and every `Cache-Control` setter in `app/`. Ran `uv run pytest -q tests/test_cache_control.py tests/test_etag.py`: 78 passed. Full `make check` left to the main reviewer (R8).

### Cache-Control guarantee
- Coverage is complete for every response that reaches the app's middleware stack. `CacheControlMiddleware` is pure ASGI, outermost (`app/main.py:89`), rewrites only `http.response.start`: covers CORS preflights (both instances), `register_error_handlers` envelopes (404/422/412), the ADM-048 500 from `UnhandledErrorMiddleware`, streamed attachments (not buffered). Tests cover preflights (admin and identity), 404/422/unrouted 404, the 500, streaming, the five ETag resources and jwks/catalog 304.
- Header parsing holds up: `getlist("cache-control")` sees every line; all lines deleted and exactly one written back (`test_middleware_single_header_line`); directives matched case-insensitively; blank/comma-only value falls back to `no-store, no-transform`.
- No cacheable value on PII/authenticated routes. Only `tokens/jwks_router.py:31` (`public, max-age=300`, public key material) and `rbac/catalog_router.py:35` (`no-cache`, public D17 catalog) set anything other than `no-store`. The new default is at least as strict as the old CORS one.
- 🟢 Responses produced outside the user middleware stack are not covered: an exception inside `DynamicCORSMiddleware` (e.g. `AppOriginRegistry` DB failure) or `RequestIdMiddleware` becomes Starlette's plain-text 500 with no `Cache-Control`, envelope or request id. Pre-existing; no sensitive body; Cloudflare does not cache 5xx by default. Out of scope.
- 🟢 `ensure_no_transform` splits on `,` without honouring quoted strings (`no-cache="x, no-transform"` would count as present) and keeps empty elements (`["no-store", ""]` → `"no-store, , no-transform"`). Handlers only; no exploit path. Optional hardening.

### Blank If-Match fails closed
- `parse_if_match` (`app/core/etag.py:67`) returns `None` only for an absent header (`None`/`[]`). FastAPI passes an empty header as `[""]`; `""`, `" "`, `" , "` → `IfMatch()` → 412 with current `ETag`, nothing changed; tested on all five resources. `*`, `*` in a list, weak tags, over-length and overflow unchanged. `["", "\"123\""]` still matches (RFC 9110 empty list elements).
- 🟢 A proxy (Cloudflare, uvicorn parser) may drop an empty header line, making the request unconditional. Outside the API's control; add a blank-`If-Match` check through Cloudflare to Ming's post-deploy check.

### OpenAPI
- `ETag` header under every 412 in `_postprocess` (`app/core/openapi.py:44`). Documentation only.

### Follow-ups (out of scope)
1. Bring the `ServerErrorMiddleware` path (exceptions inside CORS / request-id middleware) under the R6 envelope, `Cache-Control` and request id.
2. Optional: quoted-string-aware split and dropping empty elements in `ensure_no_transform`.
3. Add a blank-`If-Match` check through Cloudflare to the post-deploy manual check.
