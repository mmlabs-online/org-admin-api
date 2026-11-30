Status: READY

> READY on the defaults in `## Blocking questions for Ming` (Q1-Q6). The ticket is **High** (`app/core/errors.py`), so
> it stops at PLAN for Ming's approval and is never merged by an agent (also not under `--auto-merge`).
> Batch 2026-11-29-1. **Hotspot:** ADM-047 (same batch, access-log query-string stripping) may also add middleware in
> `app/core/` and edit `app/main.py`; see `## Assumptions` A1 for how the two diffs stay independent.

# Plan — ADM-048: Catch-all exception handler returning the R6 envelope

## Scope summary
Ticket `work/tickets/ADM-048/ticket.md`:
- Goal (line 18): "An unexpected server error answers 500 in the one error shape `{"error": {"code", "message",
  "details"}}` instead of Starlette's plain-text "Internal Server Error", without leaking internals."
- Scope (lines 25-27): "A handler for any unhandled `Exception` returns 500 with code `internal_error`, a fixed generic
  message and `details: null`." / "The full exception (type, traceback) is logged on the server with the request id;
  nothing of it goes to the client." / "Existing handlers and their responses are unchanged."
- Out of scope (lines 30-31): mapping specific DB errors to other status codes; the unused `app_debug` setting.
- Risks (line 44): "Starlette's `ServerErrorMiddleware` runs outside `CORSMiddleware`; a 500 may lose CORS headers. The
  handler must not swallow `asyncio.CancelledError` or break transaction rollback."
- Scope confirmation (line 51): Ming started the batch after being asked to confirm v1 scope — taken as confirmed.

`CLAUDE.md`:
- R6: "**One error shape**: `{"error": {"code", "message", "details"}}` via `app/core/errors.py`. Codes: 201 create …,
  204 delete, 401, 403, 404, 409, 411 …, 412 …, 413 …, 415 …, 422, 503 …" — 500 is not in the list today; this ticket
  adds `500 (internal_error)` (Q6).
- R5: "No secrets, tokens or passwords in code, logs or error details."
- R11: "never log passwords, tokens or full emails in errors."

No spec section and nothing in `work/decisions.md` covers 500 handling.

**Current state (verified):**
- `app/core/errors.py:257-260` registers handlers only for `AppError`, `RequestValidationError`,
  `StarletteHTTPException`; anything else reaches Starlette's `ServerErrorMiddleware` (outermost) → plain text, no
  `X-Request-ID`, no CORS headers. `_envelope` is at `errors.py:193`; `ErrorBody.code` description at `errors.py:171-177`.
- Middleware order (`app/main.py:68-80`): `add_middleware` prepends, so the stack is
  `ServerErrorMiddleware > RequestIdMiddleware (main.py:80) > DynamicCORS admin (73-78) > DynamicCORS identity (68-72)
  > ExceptionMiddleware > router`. A middleware added **before line 68** sits innermost, directly above
  `ExceptionMiddleware`, so its response passes through both CORS `send_wrapper`s (`cors.py:108-121`) and the
  request-id `_send` (`request_id.py:27-30`).
- `request_id.py:25` stores the id in `scope["state"]["request_id"]`.
- `app/db/session.py:24-35` (`get_session`) rolls back in the yield dependency's `except Exception` and re-raises;
  `SessionDep` is `Depends(get_session, scope="function")` (`app/api/deps.py:11`), so the rollback runs before the
  exception leaves the route — before any middleware sees it.
- `app/db/session.py:14-20`: the engine has no `hide_parameters=True`, so `str(DBAPIError)` contains `[SQL: …]
  [parameters: (…)]`; asyncpg server messages (`DETAIL: Key (email)=(…)`, `invalid input syntax …: "value"`) carry
  values even with it.
- `tests/test_openapi_contract.py:153-163` (`test_no_5xx_documented`) allows a 5xx only on the two attachment routes.
- `docs/consumers.md:93-94` says "A 500 is not readable cross-origin." — becomes false with this ticket.

## Acceptance criteria → verification
New tests are in `tests/test_unhandled_errors.py` unless another file is named.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | A route raising an unexpected exception returns 500 with `{"error": {"code": "internal_error", "message": <fixed>, "details": null}}` and `Content-Type: application/json`. | `test_500_envelope_exact`: `resp.status_code == 500`, `resp.json() == {"error": {"code": "internal_error", "message": INTERNAL_ERROR_MESSAGE, "details": None}}`, `resp.headers["content-type"] == "application/json"`; client uses `ASGITransport(app=app)` with the default `raise_app_exceptions=True`, so the test also proves the exception does not escape the app (no re-raise after the envelope). |
| 2 | Body contains no exception text, SQL, traceback or input values. | `test_500_no_leak_in_body_or_log` (secret from the request body inside a `RuntimeError` message: absent from `resp.text`; `"Traceback"`, `"SELECT"`, `"RuntimeError"` absent from `resp.text`); `test_500_db_error_log_without_parameters` (same for a real asyncpg error). Diff: the response is built from constants only — nothing depends on `exc`, the request or `app_debug`. |
| 3 | The server log records the exception with the request id. | `test_500_no_leak_in_body_or_log`: exactly one `ERROR` record from logger `app.core.errors` whose message starts `unhandled_exception`, contains `request_id=<resp.headers["x-request-id"]>`, `exc_type=RuntimeError`, the route **template** (`route=/api/v1/__test/boom/{mode}`), and at least one stack frame `test_unhandled_errors.py:<n> in _boom`; the secret, the concrete path value and any query string are absent from `caplog.text`. `test_500_db_error_log_without_parameters`: record has `sqlstate=22P02`, `exc_type=DBAPIError` (chain lists `DataError`/asyncpg type names) and neither the secret, `[parameters:` nor `[SQL:` appear in `caplog.text`. Unit: `test_db_fields_from_integrity_error` (constraint name extracted). |
| 4 | `AppError`, 422 and `HTTPException` responses unchanged. | `make check` green with no edits to existing tests except the one added assertion in `tests/test_openapi_contract.py`; `test_404_and_422_unchanged_with_middleware` asserts an unknown path still returns the 404 envelope (`not_found`, "Not Found") and a bad body the 422 `validation_error` envelope on the same app. |
| 5 | CORS headers on the 500 match those on other errors for allowed origins. | `test_500_cors_parity_identity` (allowed stoktok origin, credentialed route under `/api/v1/auth/`) and `test_500_cors_parity_admin` (allowed admin origin, Bearer test route): the 500 and a 404 from the **same route** (`mode=404` raises `NotFoundError`) have equal `access-control-allow-origin`, `access-control-allow-credentials` (identity only), `access-control-expose-headers`, `vary`, `cache-control: no-store`; both carry an `x-request-id`. |
| 6 | OpenAPI / `docs/consumers.md` mention `internal_error`. | `tests/test_openapi_contract.py › test_error_body_lists_internal_error` (the `ErrorBody.code` description contains `internal_error`); `test_no_5xx_documented` unchanged and green (500 is **not** declared per route, Q1). Diff of `docs/consumers.md` (lines 93-94 and the two error tables) and `CLAUDE.md` R6. |
| 7 | (Ticket risk) `asyncio.CancelledError` is not swallowed. | Unit `test_cancelled_error_propagates`: inner ASGI app raises `asyncio.CancelledError`; `pytest.raises(asyncio.CancelledError)` around the middleware call; no message sent, no log record. |
| 8 | (Ticket risk) Transaction rollback unchanged. | `test_500_rolls_back` (strict app): the route inserts an organization through `SessionDep`, flushes, then raises `RuntimeError`; after the 500 a fresh `select(Organization).where(slug == …)` returns nothing. |
| 9 | (Consult) An error after the response started is re-raised, not converted. | Unit `test_started_response_reraises`: inner app sends `http.response.start` (200) then raises `RuntimeError`; the middleware re-raises it, sends no second `http.response.start`, and logs one `unhandled_exception` record. |

## Ming verification after merge
None required. Optional: after the next deploy, any real 500 shows one `unhandled_exception request_id=… route=…`
line in `docker compose logs` and no uvicorn "Exception in ASGI application" block for it.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/errors.py` | Add `INTERNAL_ERROR_MESSAGE` constant, `UnhandledErrorMiddleware` (pure ASGI), the private log helpers `_exception_chain`, `_db_fields`, `_frames`, `_log_unhandled`; add `500: "internal_error"` to `_HTTP_CODES` (223-236, for an explicit `HTTPException(500)`, see A4); add `internal_error` to the `ErrorBody.code` description (171-177). Existing handlers untouched. | R6 ("via `app/core/errors.py`"), AC 1-3, 6-9 | **Yes** (`app/core/**`) |
| `app/main.py` | Import `UnhandledErrorMiddleware`; `app.add_middleware(UnhandledErrorMiddleware)` as the **first** `add_middleware` call (immediately before line 68), with a one-line comment. Nothing else. | AC 5 (innermost → CORS and request id wrap the 500) | No |
| `tests/test_unhandled_errors.py` | New: unit tests of the middleware with a tiny inner ASGI app (pattern of `tests/test_cors.py:28-45`), and API tests on `make_strict_app` with test-only routes added to that app instance. | R8, AC 1-9 | No |
| `tests/test_openapi_contract.py` | Add `test_error_body_lists_internal_error` (one assertion). `test_no_5xx_documented` unchanged. | AC 6 | No |
| `docs/consumers.md` | Line 93-94: replace "A 500 is not readable cross-origin." with "500 `internal_error` envelopes are readable too; quote `X-Request-ID` to support."; add a `500 internal_error` row to the token error table (156-165) and to the usage error table (385-393): "Unexpected server error; retry only idempotent calls (usage calls: once, same `idempotency_key`); quote `X-Request-ID`." | AC 6 | No |
| `CLAUDE.md` | R6 code list: insert `500 (\`internal_error\`, unexpected error; fixed message, \`details: null\`; ADM-048)` between 422 and 503. | AC 6, Q6 | No |

No other file. Explicitly **not** touched: `app/db/session.py` (`hide_parameters`, Q3 → follow-up), `app/core/openapi.py`
(Q1), `app/core/request_id.py`, `app/core/cors.py`, `app/core/config.py` (`app_debug`, out of scope).

## Data model / migration
None.

## API contract
No new endpoint. Cross-cutting behaviour change for every route:

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| any | any HTTP route | any | `ErrorEnvelope` `{"error": {"code": "internal_error", "message": "Internal Server Error", "details": null}}`, `Content-Type: application/json`, `X-Request-ID`, CORS headers per the route's CORS scope | 500 (replaces Starlette's `text/plain` 500) | unchanged |

Not declared in OpenAPI (Q1): no per-route or global `500` response; `test_no_5xx_documented` keeps passing. The code
is named in the `ErrorBody.code` description. Additive for clients: a plain-text 500 becomes JSON; status unchanged.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_unhandled_errors.py › test_500_envelope_exact` | AC 1; no exception escapes `ASGITransport(raise_app_exceptions=True)` |
| `… › test_500_no_leak_in_body_or_log` | AC 2, AC 3: `POST /api/v1/__test/boom/{mode}` with body `{"value": f"leak-{uuid4().hex}@example.com tok_{token_hex(8)}"}` and query `?q=<secret2>`; the route raises `RuntimeError(f"SELECT * FROM users WHERE email = '{value}'")`. The secret is built at runtime and never appears in test source, so a stack frame's source text cannot contain it. Asserts: not in `resp.text`, not in `caplog.text`; `?`/`q=` absent from the log; log has `request_id` equal to the response header, `exc_type=RuntimeError`, the route template, a frame line |
| `… › test_500_db_error_log_without_parameters` | AC 2, AC 3 (DB): the route runs `await session.execute(text("SELECT CAST(:v AS text)::integer"), {"v": secret})` → asyncpg `InvalidTextRepresentationError` (sqlstate `22P02`, server message and `[parameters: …]` both contain the secret) wrapped by SQLAlchemy `DBAPIError`. Asserts: 500 envelope; `sqlstate=22P02` in the record; secret, `[SQL:`, `[parameters:` and `invalid input syntax` absent from `caplog.text` |
| `… › test_500_cors_parity_identity` | AC 5: `make_login_app(db_session)` (origin `tests.auth_factories.ORIGIN`), route `GET /api/v1/auth/__test/boom/{mode}`; compare headers of `mode=500` vs `mode=404` (`NotFoundError`) with `Origin: ORIGIN`; equal CORS/`vary`/`cache-control`, `access-control-allow-credentials: true`, both have `x-request-id` |
| `… › test_500_cors_parity_admin` | AC 5: admin origins via `AppService(db_session).set_admin_origins(AdminOriginsSet(origins=[ADMIN_ORIGIN]), app_env="test")` (pattern `tests/test_admin_cors.py:41-50`); route `GET /api/v1/__test/admin-boom/{mode}` that depends on `current_admin` (so `BearerRouteMatcher` selects it; `make_strict_app(admin_permissions=["admin:*"])` overrides the principal); same comparison, no `access-control-allow-credentials`, `expose-headers` equals `ADMIN_POLICY.expose_headers` |
| `… › test_500_rolls_back` | AC 8: strict app, `await db_session.commit()` of setup first (fixture contract, `tests/conftest.py:239-241`); route adds `Organization(name=…, slug=f"adm048-{uuid4().hex[:8]}")` via `SessionDep`, `await session.flush()`, raises `RuntimeError`; afterwards the slug is not found |
| `… › test_404_and_422_unchanged_with_middleware` | AC 4: unknown path → 404 `not_found` "Not Found"; `POST /api/v1/__test/boom/x` with a non-JSON-object body → 422 `validation_error` |
| `… › test_cancelled_error_propagates` | AC 7 (unit, middleware around an inner app raising `asyncio.CancelledError`; recorded `send` messages empty; no `unhandled_exception` record) |
| `… › test_started_response_reraises` | AC 9 (unit: inner app sends start 200 then raises; `pytest.raises(RuntimeError)`; exactly one `http.response.start` recorded, status 200; one log record) |
| `… › test_non_http_scope_passes_through` | unit: a `lifespan` scope reaches the inner app untouched; an exception there propagates (the middleware only handles `http`) |
| `… › test_db_fields_from_integrity_error` | AC 3 (unit, pure helper): build `sqlalchemy.exc.IntegrityError("INSERT INTO users (email) VALUES ($1)", ("x@example.com",), orig)` where `orig` is a small exception with `sqlstate="23505"` whose `__cause__` has `constraint_name="uq_users_email"`; `_db_fields(exc) == ("23505", "uq_users_email")`; the line produced by `_log_unhandled` (captured) contains neither `x@example.com` nor `INSERT`. Also: a non-matching `sqlstate` (e.g. `"x y"`) or constraint (`"a b;"`) is dropped (logged as `-`) |
| `tests/test_openapi_contract.py › test_error_body_lists_internal_error` | AC 6 |

Log capture: the migrations' `fileConfig` disables existing loggers; every test reading `caplog` does
`monkeypatch.setattr(logging.getLogger("app.core.errors"), "disabled", False)` and
`caplog.at_level(logging.ERROR, logger="app.core.errors")` (pattern `tests/test_admin_auth.py:279-288`).

Test routes: added to the app returned by `make_strict_app(...)` with `app.add_api_route(...)` before building
`AsyncClient(transport=ASGITransport(app=app), base_url="http://test")`; they exist only on that test instance, so the
route-class registry (`tests/test_route_auth_classes.py`) and the OpenAPI contract (production app) are unaffected.
The `BearerRouteMatcher` builds its table on the first request (`route_classes.py:47-49`), so routes added before the
first request are classified.

## Approach
1. **Constant and helpers in `app/core/errors.py`** (below `_envelope`, line 193):
   - `INTERNAL_ERROR_MESSAGE = "Internal Server Error"` (Q2; equals `HTTPStatus(500).phrase`, the style of
     `_http_exception_handler`'s "Not Found").
   - `_exception_chain(exc) -> list[BaseException]`: `exc`, then `__cause__` or (if not `__suppress_context__`)
     `__context__`, plus `exc.orig` for `sqlalchemy.exc.DBAPIError`; cycle-safe (`id` set), max 8 entries.
   - `_db_fields(exc) -> tuple[str | None, str | None]`: first `sqlstate` attribute (str) in the chain that matches
     `^[0-9A-Z]{5}$`, and first `constraint_name` (str) matching `^[A-Za-z0-9_]{1,63}$`; via `getattr(…, None)` only —
     no `asyncpg` import (keeps mypy strict clean). SQLAlchemy's asyncpg adapter sets `sqlstate` on `exc.orig`; the
     asyncpg error (with `constraint_name`) is `exc.orig.__cause__`.
   - `_frames(exc) -> str`: `traceback.extract_tb(exc.__traceback__)`, last 30 frames, each formatted as
     `f"{basename(filename)}:{lineno} in {name}"` joined by `" | "` — **no source text, no locals, no message**.
   - `_log_unhandled(scope, exc)`: one `logger.error` call (module logger `logging.getLogger(__name__)`):
     `"unhandled_exception request_id=%s method=%s route=%s exc_type=%s chain=%s sqlstate=%s constraint=%s frames=%s"`
     with `scope["state"]["request_id"]` (or `-`), `scope["method"]`, the route template
     `getattr(scope.get("route"), "path_format", None) or "-"` (FastAPI's `APIRoute.matches` puts `route` into the
     shared scope; never `scope["path"]` or `query_string`), `type(exc).__qualname__`, the chain's type names joined by
     `<`, the two DB fields (or `-`), `_frames(exc)`. **No `str(exc)`, no `exc_info`, no headers, no body** for any
     exception (DB or not; Q4) — this is what makes the secret-in-`RuntimeError` test pass and protects the chained-DB
     case (`raise X from DBAPIError`).
2. **`UnhandledErrorMiddleware`** (pure ASGI, after the handlers in `errors.py`). Sketch (load-bearing):
   ```python
   async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
       if scope["type"] != "http":
           await self.app(scope, receive, send)
           return
       started = False

       async def _send(message: Message) -> None:
           nonlocal started
           if message["type"] == "http.response.start":
               started = True
           await send(message)

       try:
           await self.app(scope, receive, _send)
       except Exception as exc:  # not BaseException: CancelledError, KeyboardInterrupt pass
           _log_unhandled(scope, exc)
           if started:
               raise
           response = JSONResponse(
               status_code=500, content=_envelope("internal_error", INTERNAL_ERROR_MESSAGE)
           )
           await response(scope, receive, send)
   ```
   The envelope is sent through the outer `send` (CORS wrappers → RequestId → server). The exception is **not**
   re-raised after the envelope, so `ServerErrorMiddleware` and uvicorn never print `str(exc)` (security consult rec 3).
3. **`_HTTP_CODES`**: add `500: "internal_error"` so an explicit `HTTPException(status_code=500)` (none today) gets the
   same code; message stays the `HTTPStatus` phrase, equal to `INTERNAL_ERROR_MESSAGE`.
4. **`ErrorBody.code` description**: append `internal_error` after `service_unavailable`.
5. **`app/main.py`**: before line 68 add
   `# Added first = innermost: the 500 envelope passes through both CORS wrappers and the request id (ADM-048).`
   `app.add_middleware(UnhandledErrorMiddleware)`. `register_error_handlers(app)` (line 121) unchanged.
6. **Docs**: `docs/consumers.md` (three spots, Files table); `CLAUDE.md` R6 list (Q6).
7. **Tests** as listed; `make check`.

Rules: **R1** — no layer change (core middleware; services still raise `AppError`). **R4** — no audit on 500 (Q5).
**R5/R11** — response from constants; log line without messages, SQL, parameters, query strings, headers or bodies.
**R6** — one envelope via `errors.py`; 500 added to the list. **R7** — `hide_parameters`, streamed-response re-raise
and outer-middleware failures go to follow-ups. **R8** — tests above; `make check`. **R9** — no API shape change.

Estimated diff: ~90 lines app code, ~230 lines tests, ~10 lines docs. One cycle; no split.

## Specialist input used
- api-platform-engineer rec 1 (contract) — adopted; message text per Q2. Rec 2 (pure ASGI, innermost, route template,
  re-raise if started, `Exception` only) — adopted. Rec 3 (CORS parity vs a 404 on the same route, both CORS scopes) —
  adopted (AC 5). Rec 4 (rollback unchanged + test) — adopted (AC 8). Rec 5 (no OpenAPI 500, keep
  `test_no_5xx_documented`, document in consumers.md) — adopted; the "optional OpenAPI description note" is covered by
  the `ErrorBody.code` description. Rec 6 (CLAUDE.md R6) — adopted (Q6). Rec 8 tests — adopted. Its suggestion
  `logger.exception(...)` — **rejected**: it prints `str(exc)` (its own risk 2); replaced by the message-free line.
- security-architect rec 1-3 — adopted (no re-raise after the envelope, verified with `raise_app_exceptions=True`).
  Rec 4 (fixed body) — adopted; capitalisation per Q2. Rec 5 (no `str(exc)` for DB errors; sqlstate/constraint/type +
  frames) — adopted and **extended to all exceptions** (Q4): the same consult's rec 7 requires the `RuntimeError`
  secret to be absent from logs, which `exc_info=True` would violate; frames are formatted without source text so a
  literal in a `raise` line cannot leak either. Rec 6 (`hide_parameters=True`) — not in this ticket (Q3, follow-up).
  Rec 7 tests — adopted. Rec 8 (docs + ErrorBody + R6) — adopted. Risks 1 and 3 (failures outside the middleware;
  mid-stream errors) — accepted and recorded as follow-ups (A3).
- Both consults' open questions are carried into Q1-Q5.

## Split proposal
None.

## Blocking questions for Ming
Status is READY on these defaults; the High gate stops here for your approval anyway.

1. **Declare 500 in OpenAPI?** Default: **no** — only named in the `ErrorBody.code` description and
   `docs/consumers.md`; `test_no_5xx_documented` stays as is. (Alternative: one shared `components.responses
   .InternalError` on every operation + a contract-test change.)
2. **Message text.** Default: **"Internal Server Error"** (= `HTTPStatus(500).phrase`, same style as the framework
   errors "Not Found", "Method Not Allowed"). Alternative: "Internal server error" (security consult; sentence case like
   "Too many requests").
3. **`hide_parameters=True` on the runtime engine (`app/db/session.py`) in this ticket?** Default: **no** —
   follow-up ticket (High, `app/db/**`, R7); this ticket's log line never prints `str(exc)`, so it is defence in depth
   only.
4. **Stack trace for non-DB exceptions?** Default: **yes** — type chain + stack frames (`file:line in function`, no
   source text) for every exception; the exception **message is not logged for any exception**, DB or not. Alternative
   (security consult Q2): also log `str(exc)` for non-DB exceptions — more debuggable, but a `ValueError` carrying user
   input or a chained DB error would leak into logs, and the "secret not in log" test would have to be dropped.
5. **Audit entry on a 500?** Default: **no** — R4 covers completed or denied mutations; the request id correlates the
   log line; the rolled-back transaction leaves no partial audit row.
6. **Edit `CLAUDE.md` R6 to list `500 (internal_error)`?** Default: **yes**.

## Assumptions
- **A1 — Hotspot with ADM-047** (same batch). Shared file: `app/main.py`; possibly `app/core/` (new module). This plan
  adds code only to `app/core/errors.py` (no new `app/core/` file) and in `app/main.py` exactly one import line and one
  `add_middleware` call + comment placed **before** the first `DynamicCORSMiddleware` call (line 68). Invariant for
  whichever ticket rebases second: `UnhandledErrorMiddleware` stays the first `add_middleware` call (innermost); an
  access-log middleware from ADM-047 belongs outside it (added after it, e.g. next to `RequestIdMiddleware`) so it logs
  the 500 status this middleware produces. Neither ticket's tests depend on the other; a textual conflict in the import
  block of `main.py` is the only expected rebase.
- **A2** — `ADM-007` (IN_PROGRESS, pipeline) does not touch `errors.py` or `main.py`; no other open ticket edits them.
- **A3 — Known limits (follow-ups, not in the diff):** (a) errors raised **outside** this middleware
  (`RequestIdMiddleware`, `DynamicCORSMiddleware` origin lookup) still produce Starlette's plain-text 500; (b) an error
  after `http.response.start` (streamed CSV export, attachment content) is re-raised, so uvicorn still logs it with
  `str(exc)` — candidate follow-up: re-raise a sanitized exception `from None`; (c) `hide_parameters=True` (Q3);
  (d) `app_debug` unused (ticket out of scope).
- **A4** — `_HTTP_CODES[500]` is additive: no code raises `HTTPException(500)` today, so no existing response changes.
- **A5** — Background work: `EmailDispatcher` runs outside the request (ADR-0007) and is unaffected; Starlette
  `BackgroundTasks` exceptions occur after the response started and are re-raised as today.
- **A6** — SQLAlchemy's asyncpg adapter exposes `sqlstate` on `DBAPIError.orig` and the asyncpg error (with
  `constraint_name`) as `orig.__cause__`; the helper reads both via `getattr` and degrades to `-` if absent, so a
  SQLAlchemy upgrade cannot break the handler (only the `sqlstate=22P02` assertion would show it).
- **A7** — `ExceptionGroup` from an anyio task group is an `Exception` and is handled; a group containing only
  `CancelledError` is a `BaseExceptionGroup` and propagates.
