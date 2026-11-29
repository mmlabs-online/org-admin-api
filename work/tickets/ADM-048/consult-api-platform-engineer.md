# Consult — api-platform-engineer — ADM-048 (2026-11-29)

**Findings**
- `app/core/errors.py:257-260` registers only `AppError`, `RequestValidationError`, `StarletteHTTPException`; `_envelope` (errors.py:193) is the one builder; `_HTTP_CODES` (errors.py:223) has 503 `service_unavailable`, no 500.
- Starlette puts a handler keyed on `Exception`/500 in `ServerErrorMiddleware` (outermost). Stack: ServerError > RequestId (main.py:80) > DynamicCORS ×2 (main.py:68-78) > ExceptionMiddleware > routes.
- `add_exception_handler(Exception, …)` gives the right body but bypasses RequestIdMiddleware and both CORS wrappers: no `X-Request-ID`, no CORS or `Cache-Control: no-store` (cors.py:108-121). ServerErrorMiddleware re-raises after sending (fine for uvicorn's log; httpx ASGITransport in tests/conftest.py:194,250 re-raises unless `raise_app_exceptions=False`).
- `request.state.request_id` set by RequestIdMiddleware (request_id.py:25).
- `tests/test_openapi_contract.py:160-163` (`test_no_5xx_documented`) allows 5xx only on the two attachment routes (503).
- `openapi.py:36-43` rewrites any 4xx/5xx response into the envelope and adds `X-Request-ID`.
- `docs/consumers.md:154-165` error table; line 396 says retry on 5xx.

**Recommendations**
1. Contract: 500, `internal_error`, message "Internal Server Error" (one pinned constant), `details: null`, `Content-Type: application/json`.
2. Not `add_exception_handler(Exception, …)` alone. Add a small pure-ASGI `UnhandledErrorMiddleware` in app/core/ (e.g. errors.py), registered first (innermost user middleware): try/except `Exception` around `await self.app(...)`; `logger.exception("unhandled_error request_id=%s method=%s path=%s", …)` with the route path, never the query string; if `http.response.start` not yet sent, send the 500 envelope through the same `send` (so RequestId and CORS wrap it); if started, re-raise; never catch `BaseException` (CancelledError passes).
3. CORS parity then comes for free; tests with an allowed Origin on `/api/v1/auth/*` and a Bearer route, headers compared with a 404 on the same route.
4. Transactions: the exception leaves the route and the session dependency before the middleware, so rollback is unchanged (yield-dependency cleanup runs first); test nothing is committed.
5. OpenAPI: don't declare 500 per route or globally; keep `test_no_5xx_documented`; document in docs/consumers.md next to line 154 (500 `internal_error`, retry only idempotent calls, quote `X-Request-ID`); optional one-line OpenAPI `description` note. Alternative if Ming wants it in the schema: one shared `components.responses.InternalError` (contract test change).
6. CLAUDE.md R6: add `500 (internal_error)` to the code list (Ming approves).
7. Compatibility: additive — plain-text 500s become JSON.
8. Tests: test-only route raising `RuntimeError("secret SELECT …")` → 500, exact body, no leak, `X-Request-ID` equal to the id in the log record (caplog); `raise_app_exceptions=False` if needed; a case raising after the response has started.

**Risks**
- A bare `Exception` handler passes the body test but lacks request id and CORS headers.
- The middleware must not log bodies, headers or query strings (R5); `logger.exception` includes the exception message (may hold SQL/values) — server-side, treat logs as sensitive.
- Negligible overhead.

**Open questions for Ming (defaults)**
- Declare 500 in OpenAPI — no, docs only.
- Message — "Internal Server Error".
- `/api/v1/auth/*` 500s send `Cache-Control: no-store` — yes (comes from the CORS wrapper).
