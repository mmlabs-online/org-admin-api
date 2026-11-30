## Attempt 1 — 2026-11-30

### Files touched
| File | Required because |
|---|---|
| app/core/errors.py | `UnhandledErrorMiddleware`, `INTERNAL_ERROR_MESSAGE`, message-free log helpers, `500: internal_error` in `_HTTP_CODES`, `ErrorBody.code` description |
| app/main.py | first `add_middleware` call (innermost) + import |
| tests/test_unhandled_errors.py | new, plan test list (11 tests) |
| tests/test_openapi_contract.py | `test_error_body_lists_internal_error` |
| docs/consumers.md | 500 line and two error-table rows |
| CLAUDE.md | R6 lists 500 (`internal_error`) |

### Tests added / changed
- tests/test_unhandled_errors.py: envelope_exact, no_leak_in_body_or_log, db_error_log_without_parameters, cors_parity_identity, cors_parity_admin, rolls_back, 404_and_422_unchanged, cancelled_error_propagates, started_response_reraises, non_http_scope_passes_through, db_fields_from_integrity_error.
- tests/test_openapi_contract.py › test_error_body_lists_internal_error.
- Changed (see Out-of-plan): three existing tests that expected the exception to escape the client now assert the 500 envelope.

### Checks (actual output summary)
- ruff check / format --check app tests migrations: all passed / 454 files formatted
- mypy app: Success, no issues found in 217 source files
- alembic check (local dev DB): No new upgrade operations detected
- pytest: 4614 passed, 2 warnings (full run after fixes; first run had 3 failures, fixed below)

### Out-of-plan files
- tests/test_admin_auth.py (`test_session_lookup_error_is_not_allowed`), tests/test_auth_token_super_admin.py (`test_audit_failure_blocks_token`), tests/test_bug_reports_submit.py (`test_submit_audit_failure_rolls_back_report`): each used `pytest.raises(RuntimeError)` around the client call, which the plan's behaviour (no re-raise after the envelope) makes impossible. Now assert 500 + `internal_error`; their rollback/no-row assertions are unchanged.

### Follow-ups (noticed, not done)
- `hide_parameters=True` on the runtime engine (app/db/session.py, High).
- Errors outside the middleware (RequestIdMiddleware, CORS origin lookup) still give plain-text 500; mid-stream errors are re-raised with `str(exc)` in uvicorn logs.
- `app_debug` setting unused.

### Scope self-check
- Could the diff be smaller? No.
- `_exception_chain` follows `DBAPIError.orig` then the driver error's `__cause__` (plan sketch added orig alongside; that missed `constraint_name`).
