
# Attempt 1

Environment: local Postgres on localhost:5432 (trust auth; DBs org_admin, org_admin_test), no Docker.

## Files touched
- `.github/scripts/release_log.py` — `BOOKKEEPING_RE`, `is_bookkeeping`, skip + count in `main`, summary line. Required because criteria 1, 2.
- `tests/test_release_log_script.py` — two new tests at the end (+ `import pytest`). Required because criteria 1, 2.
- `docs/release-log.md` — one rule line. Required because criterion 3.

## Tests added
`test_bookkeeping_prs_are_skipped`, `test_summary_line_reports_skipped`.

## Checks (run individually; `make check` not run as-is)
- Known pre-existing failure: ruff check (14 errors) and ruff format --check (1 file) only in kit-managed `.github/scripts/risk_tier.py`; not touched. No other ruff findings.
- `mypy app`: Success: no issues found in 220 source files.
- `pytest -q`: 4751 passed, 2 warnings in 828.89s.

## Out-of-plan files
None.

## Follow-ups
- Copy the script to app repos (with ADM-064's copy).

## Scope self-check
Only the three planned files changed; `change_item` untouched.
