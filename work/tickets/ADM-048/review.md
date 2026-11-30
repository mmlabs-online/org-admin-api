## Attempt 1 — 2026-11-30
Verdict: PASS

Reviewed: commit e0790e6 (diff vs ad5fa8d) on `claude/festive-volta-rikup7`. Risk tier (`python3 -I .github/scripts/risk_tier.py --base origin/main`): **high** (`app/core/errors.py`). Never agent-merged; Ming merges.

### Checks (run by reviewer)
- `uv run ruff check app tests migrations` — All checks passed (exit 0).
- `uv run ruff format --check app tests migrations` — 454 files already formatted (exit 0).
- `uv run mypy app` — Success: no issues found in 217 source files.
- `uv run pytest -q` (full, local Postgres `org_admin_test`) — 4614 passed, 2 warnings in 802 s (exit 0). Matches impl-log.
- `uv run alembic check` (local dev DB `org_admin`) — No new upgrade operations detected.
- `tests/test_unhandled_errors.py` alone — 11 passed.
- Extra (scratch script, real asyncpg on `org_admin_test`): `_log_unhandled` on a real `22P02` gives `exc_type=DBAPIError chain=DBAPIError<AsyncAdapt_asyncpg_dbapi.Error<InvalidTextRepresentationError sqlstate=22P02 constraint=-`; on `RuntimeError` raised `from` a real unique violation it gives `chain=RuntimeError<IntegrityError<AsyncAdapt_asyncpg_dbapi.UniqueViolationError<UniqueViolationError sqlstate=23505 constraint=uq_t_e`. Neither line contains the bound value, SQL or the server message.

### Acceptance criteria
- [x] 500 with exact envelope + `application/json` — `app/core/errors.py:356-359` builds `JSONResponse(500, _envelope("internal_error", INTERNAL_ERROR_MESSAGE))` from constants only (`errors.py:267`); `tests/test_unhandled_errors.py:97` `test_500_envelope_exact` asserts `resp.json() == {"error":{"code":"internal_error","message":"Internal Server Error","details":None}}`, `content-type == "application/json"`, and runs on `ASGITransport` with the default `raise_app_exceptions=True` → proves no re-raise after the envelope.
- [x] No exception text, SQL, traceback or input in the body — `test_500_no_leak_in_body_or_log` (`tests/test_unhandled_errors.py:106`): runtime-built secret, "Traceback", "SELECT", "RuntimeError" absent from `resp.text`; `test_500_db_error_log_without_parameters` (`:127`) for a real asyncpg error.
- [x] Server log records the exception with the request id; no message/SQL/params/input in logs — `_log_unhandled` (`errors.py:311-325`) logs request id from `scope["state"]` (set by `app/core/request_id.py:25`), method, route **template**, type, type chain, sqlstate, constraint, frames (`file:line in func`, `errors.py:305-308`); never `str(exc)` / `exc_info`. Tests: request id equals `X-Request-ID` header, route template present, secret/query string/concrete path absent from `caplog.text` (`:106-124`); `sqlstate=22P02`, no `[SQL:`, `[parameters:`, `invalid input syntax` (`:127-140`); unit `test_db_fields_from_integrity_error` (`:272`) incl. regex rejection of malformed sqlstate/constraint.
- [x] `AppError`, 422, `HTTPException` unchanged — handlers untouched (`register_error_handlers` unchanged); only additive `500: "internal_error"` in `_HTTP_CODES` (`errors.py:244`; no code raises `HTTPException(500)`). `test_404_and_422_unchanged_with_middleware` (`:189`); full suite green.
- [x] CORS parity — middleware is the first `add_middleware` (`app/main.py:67`) → innermost, inside both `DynamicCORSMiddleware` (`main.py:73,78`) and `RequestIdMiddleware` (`main.py:85`). `test_500_cors_parity_identity` (`:157`, credentialed) and `test_500_cors_parity_admin` (`:166`, Bearer scope, `ADMIN_POLICY.expose_headers`) compare 500 vs 404 on the **same route**: allow-origin, expose-headers, vary, `cache-control: no-store`, credentials, `x-request-id`.
- [x] OpenAPI / `docs/consumers.md` mention `internal_error` — `ErrorBody.code` description (`errors.py:184`) + `tests/test_openapi_contract.py:166` `test_error_body_lists_internal_error`; `test_no_5xx_documented` (`:160`) unchanged and green (500 not declared per route, Q1). `docs/consumers.md:94` (old "A 500 is not readable cross-origin" replaced), `:166` token table, `:395` usage table (retry once with same `idempotency_key`). `CLAUDE.md:58` R6 lists `500 (internal_error …; ADM-048)` between 422 and 503 (Q6 approved).
- [x] Pure ASGI, `Exception` only, CancelledError propagates — `errors.py:328-359`, `except Exception` at `:352`; `test_cancelled_error_propagates` (`:208`): raises, nothing sent, no log record. Non-HTTP scopes pass through (`:240`).
- [x] Re-raise if response started — `errors.py:354-355`; `test_started_response_reraises` (`:223`): one `http.response.start` (200), RuntimeError re-raised, one log record.
- [x] Rollback unchanged — `app/db/session.py` untouched; `get_session` rolls back in the yield dependency (`session.py:33-35`, function scope `app/api/deps.py:11`) before the middleware sees the exception. `test_500_rolls_back` (`:179`): flushed org row absent after the 500.
- [x] ADM-047's access-log filter untouched — `app/core/access_log.py` and `install_access_log_filter()` call not in the diff.

### Deviations judged
1. **Three existing tests changed from `pytest.raises(RuntimeError)` to 500 `internal_error`** (`tests/test_admin_auth.py:355-357`, `tests/test_auth_token_super_admin.py:504-507`, `tests/test_bug_reports_submit.py:538-541`). Intended and necessary: the approved plan (security consult rec 3, AC 1) requires the exception not to escape the app, so `pytest.raises` around the client call cannot hold any more. The diff removes only the `pytest.raises` wrapper; the rollback/no-row assertions are intact (`_rows(...) == []` at `test_auth_token_super_admin.py:507`, `_count(...) == (0, 0)` at `test_bug_reports_submit.py:541`); `test_session_lookup_error_is_not_allowed` never had a row assertion and still proves the request is not allowed (500, not 200). Not masking a regression: the injected `RuntimeError` is the only failure in each test and the status is now asserted explicitly. Correctly recorded under `Out-of-plan files` in impl-log. Accepted.
2. **`_exception_chain` follows `DBAPIError.orig`, then `orig.__cause__`** (`errors.py:273-289`) instead of the plan's "exc + `__cause__`/`__context__`, plus `orig` alongside". Behaviour is equivalent or better: SQLAlchemy raises `DBAPIError` from `orig` (so its `__cause__` is `orig` anyway), and the asyncpg error carrying `constraint_name` is `orig.__cause__`; verified on a real unique violation (chain and `constraint=uq_t_e` above). Cycle-safe (`id` set), capped at 8, only `getattr` + strict regexes on the two fields, nothing message-bearing logged. Recorded in impl-log scope self-check. Accepted.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R1 (core middleware, no layer change), R5/R11 (constant body; log line without messages, SQL, parameters, query strings, headers, bodies), R6 (one envelope via `errors.py`; 500 added to the list), R7 (all files in the plan's file list or justified), R8 (green checks; tests cover AC 1-9), R9 (no API shape change; 500 not declared in OpenAPI per approved Q1).

### Blockers from review agents
None — appsec-engineer `security-review.md` Attempt 1: PASS, no 🔴/🟡.

### Nits (do not block)
- `tests/test_unhandled_errors.py:138`: `"exc_type=DBAPIError" in … or "DBAPIError" in …` — the second disjunct subsumes the first; the real line is `exc_type=DBAPIError`, so the first alone would be a stronger assertion.
- `app/core/errors.py:289` `return chain[:8]` is redundant (loop already caps at 8); `_log_unhandled` walks the chain twice (`_db_fields` and `:321`). Harmless.
- `docs/consumers.md:94` is longer than the surrounding wrapped lines.
- Test debuggability: unexpected exceptions in route tests now surface as a 500 with a message-free log line instead of a traceback in pytest output. Acceptable trade-off; worth knowing when a test fails with an unexplained 500.

### Follow-ups (out of scope)
- `hide_parameters=True` on the runtime engine (`app/db/session.py`, High; Q3 default).
- Errors raised outside the middleware (`RequestIdMiddleware`, CORS origin-registry lookup) still give Starlette's plain-text 500.
- Errors after `http.response.start` (streamed CSV export, attachment content) are re-raised, so uvicorn logs `str(exc)`; candidate: re-raise a sanitized exception `from None`.
- Unused `app_debug` setting.
