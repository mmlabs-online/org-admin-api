# Security review — ADM-048 (Attempt 1, appsec-engineer, 2026-11-30)

Saved by the orchestrator (the appsec agent is read-only at REVIEW; code read only — the reviewer ran the suite).

**Verdict: PASS** — no 🔴, no 🟡.

Scope: commit e0790e6 (diff `ad5fa8d..e0790e6`).

## Verified
- **Client body:** `UnhandledErrorMiddleware.__call__` (`app/core/errors.py:345-359`) always returns `_envelope("internal_error", INTERNAL_ERROR_MESSAGE)`, `details=None`; nothing from `exc`, the request or `app_debug` (`config.py:41`, unused; `FastAPI(...)` gets no `debug=`).
- **Logs:** one `logger.error` in `_log_unhandled` (errors.py:311-326), no `exc_info`, no `str(exc)`/`repr`/args; logs the server-generated request id, `scope["method"]`, route template `route.path_format` (unmatched → `-`; never raw path or query), exception class `__qualname__`s of the chain, `sqlstate` (`^[0-9A-Z]{5}$`) and `constraint_name` (`^[A-Za-z0-9_]{1,63}$`), frames as `basename:lineno in funcname` (no source text, no locals).
- **DB exceptions:** `_exception_chain` (errors.py:273-289) walks `DBAPIError.orig`, `__cause__`, `__context__` (respecting `__suppress_context__`), max 8 steps, cycle guard; never reads `detail`, `orig.args`, `statement`, `params` — asyncpg `DETAIL: Key (email)=(…)`, SQLAlchemy `[SQL: …] [parameters: …]`, hashes cannot reach the log (`test_db_fields_from_integrity_error`, `test_500_db_error_log_without_parameters`, regex refusing `"x y"`, `"a b;"`).
- **BaseException:** `Exception` only — `CancelledError`, `KeyboardInterrupt`, `SystemExit` pass untouched (`test_cancelled_error_propagates`); `ExceptionGroup` caught, children not walked (no leak).
- **After response started:** safe log line, then re-raise; Starlette re-raises; uvicorn logs the full traceback — now only for this path (previously every 500).
- **Rollback / audit (R4):** `app/db/session.py`, `audit/service.py` unchanged; `get_session` rolls back before the middleware; `record_failure` and `DENIED_ERRORS` (`_app_error_handler`) unchanged; `test_500_rolls_back`.
- **Authorization / CORS:** order UnhandledError (innermost) → identity CORS → admin CORS → RequestId (outermost); no auth dependency changed; `DynamicCORSMiddleware` (`cors.py:86-120`) decides on origin only — 500 readable cross-origin only for `is_allowed` origins; credentials still only on `/api/v1/auth/*`; parity tests vs 404 on both route types.
- **Cookies:** new `JSONResponse` drops any `Set-Cookie` set before failing (matches S2 commit-before-cookie).
- **Three changed tests:** `tests/test_admin_auth.py:355-357` (still denied), `tests/test_auth_token_super_admin.py:504-507`, `tests/test_bug_reports_submit.py:538-541` (keep `_rows == []`, `_count == (0, 0)`); `ASGITransport` default `raise_app_exceptions=True` proves no re-raise — no regression hidden.

## Findings (all 🟢)
- errors.py:353-354 started-response re-raise → uvicorn logs `str(exc)`: possible in the bug-report attachment `StreamingResponse` (`bug_reports/router.py:243`, Drive client errors may carry URLs/file ids) and `BackgroundTasks` (`dispatcher.enqueue`, `auth/router.py:351,395`, `auth/deps.py:132`, `invitations/router.py:86`) — accepted risk, follow-up.
- `app/db/session.py` engine without `hide_parameters=True` — follow-up (Ming, High; CLI precedent `app/cli.py:244,261`).
- `tests/test_unhandled_errors.py:136` weak `or` assertion — the ban-list (137-138) is the real check.
- No test for a disallowed origin on a 500 — not a defect; a one-line check would lock it in.
- Positive: never logs exception messages, even for non-DB exceptions (stricter than the consult).

## Follow-ups (out of scope)
1. Safe logging for mid-stream download failures; check what `BackgroundTasks` can raise.
2. `hide_parameters=True` on the runtime engine (High, Ming).
3. Errors outside the new middleware (CORS `is_allowed` DB lookup, `RequestIdMiddleware`) still give Starlette's plain-text 500.
