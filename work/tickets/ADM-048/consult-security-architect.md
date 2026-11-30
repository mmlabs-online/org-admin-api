# Consult — security-architect — ADM-048 (2026-11-29)

**Findings**
1. `app/core/errors.py:257-260`: handlers only for `AppError`, `RequestValidationError`, `StarletteHTTPException`; anything else falls through to Starlette's `ServerErrorMiddleware` → plain text.
2. `add_exception_handler(Exception, …)` lands on `ServerErrorMiddleware` (outermost, outside `RequestIdMiddleware` and both `DynamicCORSMiddleware`, `app/main.py:68-80`): the 500 loses CORS headers and `X-Request-ID`; Starlette re-raises after the handler, so uvicorn logs "Exception in ASGI application" with the full traceback and `str(exc)` (not app-controlled).
3. `app/db/session.py:14-20`: engine has no `hide_parameters=True`; a SQLAlchemy `DBAPIError` puts `[SQL: …] [parameters: (…)]` into `str(exc)` (emails, token hashes, Argon2 hashes). asyncpg `DETAIL: Key (email)=(…)` survives even with `hide_parameters`. Precedent: CLI uses `hide_parameters=True` (`app/cli.py:244,261`).
4. `app/db/session.py:33-35`: rollback happens in the yield dependency before the exception reaches an outer converter — unchanged; success audits in the same transaction discarded as before.
5. Denied-audit paths (`audit/service.py:160-200`): `record_failure` rolls back, commits the denied row alone, logs only `type(exc).__name__` on failure; `DENIED_ERRORS` still reach `_app_error_handler` (403/409) — unaffected; that log line is the model for safe logging.
6. `app/core/request_id.py:25` stores the id in `scope["state"]` (readable as `request.state.request_id`).
7. `app/core/config.py:41` `app_debug` unused — nothing may add exception detail based on it.

**Recommendations**
1. Pure ASGI middleware in `app/core/`, added first in `create_app` (innermost under both CORS middlewares and RequestIdMiddleware) — CORS and request id on the 500. Not `add_exception_handler(Exception)`.
2. Catch `Exception` only (CancelledError, KeyboardInterrupt, SystemExit propagate); track `http.response.start` — if started, re-raise.
3. Do not re-raise after sending the envelope (uvicorn never logs `str(exc)`); test with httpx `ASGITransport(raise_app_exceptions=True)` that the exception does not escape.
4. Body fixed: `{"error":{"code":"internal_error","message":"Internal server error","details":null}}`; nothing depends on `exc`, the request or `app_debug`.
5. One log line: `logger.error("unhandled_exception request_id=%s method=%s path=%s exc_type=%s", …)` with the route template path (no raw path / query string). For `SQLAlchemyError` / asyncpg exceptions: no `str(exc)` — log `exc_type`, `sqlstate`, `constraint_name` (from `exc.orig`) and stack frames only (`traceback.format_tb`). Others: `exc_info=True` acceptable; tests confirm no submitted email/password in the record.
6. Defence in depth: `hide_parameters=True` on the engine (`app/db/session.py`, High, outside the file list) — only if Ming approves (Q1), else follow-up.
7. Tests: `RuntimeError("secret@x.com tok_…")` → 500 envelope, `application/json`, no secret in body or logs; DB error → log has `sqlstate`, no parameters; CORS header for an allowed origin and `X-Request-ID` equal to the logged id; `CancelledError` propagates; rollback check.
8. `internal_error` in the `ErrorBody.code` description, the 500 list in `docs/consumers.md`, and the CLAUDE.md R6 list.

**Risks**
- Errors in middleware outside the new one (CORS registry lookup, request id) still produce plain text — document.
- `exc_info` on non-DB exceptions carrying user input (e.g. a `ValueError` message) can leak into logs — 5 limits but cannot rule out.
- Streaming responses failing mid-stream can't be converted — re-raise (2).

**Open questions for Ming (defaults)**
- Q1 `hide_parameters=True` on the runtime engine in this ticket — no, follow-up (R7).
- Q2 Full traceback for non-DB exceptions — yes (stack frames + type; message kept only for non-DB exceptions).
- Q3 Audit entry on 500 — no (R4 covers completed or denied mutations; request id correlates).
