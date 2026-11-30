## Attempt 1 — 2026-11-30

Environment: no Docker, local Postgres 16. Tests ran with
`TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/org_admin_test_impl`
(another process used `org_admin_test`). `make lint` is red on main (installed ruff flags the kit file
`.github/scripts/risk_tier.py`, untouched), so lint ran on `app tests migrations` only. All of Q1, Q2 and Q3 defaults
(and A4) were implemented.

### Files touched
| File | Required because |
|---|---|
| `app/modules/attachments/sweep.py` | New `live_files` Protocol, candidates keyed by file id, mismatch count, [Q2] overlap guard, [Q3] `SweepRecorder` hook |
| `app/modules/bug_reports/repository.py` | `BugReportAttachmentRepository.live_files` (chunks of 500) |
| `app/modules/bug_reports/attachment_sweep.py` (new) | `DbReferenceChecker`, [Q3] `AuditSweepRecorder` |
| `app/cli.py` | Wire checker/recorder to the DB scope, explicit refusal map, new messages, docstring |
| `app/modules/audit/actions.py` | [Q3] two actions |
| `tests/test_attachments_sweep.py`, `tests/test_cli_attachments.py` | New Protocol in the fakes; no-checker CLI test replaced; T8, T10-T12 |
| `tests/test_attachments_sweep_db.py` (new) | T1-T7, T9, T13-T19, chunking test |
| `docs/deploy.md`, `docs/adr/0018-attachment-storage-google-drive.md` | Runbook and ADR §8 amendment |

### Tests added / changed
- `tests/test_attachments_sweep_db.py`: T1-T7, T9, T13-T19 plus `test_live_files_chunks`.
- `tests/test_attachments_sweep.py`: `test_boundaries` (T8); fakes updated.
- `tests/test_cli_attachments.py`: `test_sweep_db_unreachable_refuses` (T10), `test_sweep_usage_and_not_configured_never_open_the_db` (T11), `test_sweep_output_has_no_drive_ids` extended with `caplog` at DEBUG (T12).

### Checks (actual output summary)
- ruff check app tests migrations: All checks passed!
- ruff format --check app tests migrations: 456 files already formatted
- mypy app: Success: no issues found in 218 source files
- pytest (full): 4636 passed, 2 warnings in 1069.97s
- alembic check: not run (no model or migration change)

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- F-a, F-b, F-c from plan.md (unchanged).
- With an injected `reference_checker` and no `session_scope`, the CLI writes no audit rows (test seam only; production always builds both).

### Scope self-check
- Could the diff be smaller? No.
- Diff size: about +290 / -85 product and test edits plus 63 and 426 new lines.
