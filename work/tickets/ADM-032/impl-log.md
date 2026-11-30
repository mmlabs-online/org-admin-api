## Attempt 1 — 2026-11-30

### Files touched
| File | Required because |
|---|---|
| docs/consumers.md | New section "Reporting a bug" (submit, upload, EXIF, errors, per-file failures, privacy), after "Accounts and joining an app". |

### Tests added / changed
- None (docs only). Guide checked against `app.cli openapi` output: paths, `account_id` query param, `X-MM-App` header, request fields (BugReportCreate), image content types, response codes 201/401/403/409/411/413/415/422/429/503.

### Checks (actual output summary)
- ruff check app tests migrations: All checks passed
- ruff format --check: 459 files already formatted
- mypy app: Success: no issues found in 219 source files
- test: not run (docs only)
- Manual local run of the snippets: not done (no browser/Docker here).

### Out-of-plan files
None. (The optional bug-reports mention in "Calling the identity API from the browser" was not added.)

### Follow-ups (noticed, not done)
- `_UPLOAD_ERRORS` in app/modules/bug_reports/auth_router.py lists `email_unverified` under 401; the code returns 403 (guide says 403). `debt` issue per Ming's default.
- Retention text (90 days after done / 365 days after creation) checked against app/modules/bug_reports/retention.py (ADM-031).

### Scope self-check
- Could the diff be smaller? No.
- Diff size: one docs section (+~150 lines) plus this log.

## Attempt 2 (REWORK)

- docs/consumers.md: fixed `attachment_upload_busy` meaning (server-wide capacity, `Retry-After: 5`; sequential advice now cites the per-user rate limit) in the bullet and the error table; fixed nit on the canvas comment ("anything but JPEG becomes PNG").
- Checks: ruff check, ruff format --check, mypy app run (see below).
- Out-of-plan files: none. Follow-ups: none new.
