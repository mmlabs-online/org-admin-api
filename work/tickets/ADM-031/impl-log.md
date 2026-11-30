## Attempt 1 — 2026-11-30

Environment: no Docker; local Postgres 16 (postgres/postgres). Tests ran with
`TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/org_admin_test`.
Plan `Status: BLOCKED` read as READY: Ming approved Q1-Q3 with the defaults (ticket.md notes). ADM-030b (PR #117)
is merged and matched the plan's assumptions (live row = `file_deleted_at IS NULL`, Drive first then mark, overlap
guard); no behaviour difference found.

### Files touched
| File | Required because |
|---|---|
| `app/modules/bug_reports/retention.py` (new) | repository + service of the purge (AC1-AC3, R1) |
| `app/modules/audit/actions.py` | `bug_report_attachments.purged`, `bug_reports.purged` (R4) |
| `app/cli.py` | command `bug-reports-purge [--apply]`, docstring, usage and fixed messages |
| `tests/test_bug_reports_retention.py` (new) | service/repository tests |
| `tests/test_cli_bug_reports_purge.py` (new) | CLI tests |
| `docs/deploy.md` | runbook section, cross-reference in the sweep section |
| `docs/adr/0023-bug-report-attachments.md` | dated note: Drive first, mark second, under the report lock |

### Tests added / changed
- test_bug_reports_retention.py: test_done_attachments_boundary (T1), test_reopened_report_keeps_files_and_redone_restarts_the_clock (T2),
  test_report_reopened_after_candidate_selection_is_kept (T3), test_report_locked_by_another_session_is_skipped (T4),
  test_reports_older_than_365_days_deleted_with_attachments (T5), test_old_report_with_failing_file_is_kept (T6),
  test_drive_failure_on_one_of_three + test_drive_404_marks_the_row (T7), test_phase_stops_on_auth_failed,
  test_phase_stops_after_three_unavailable, test_timeout_counts_as_unavailable (T8), test_drive_not_configured (T9),
  test_audit_failure_after_drive_delete_self_heals (T10), test_dry_run_changes_nothing,
  test_dry_run_transaction_is_read_only, test_cutoffs_refuse_below_the_floor,
  test_delete_batch_respects_limit_when_subquery_rescanned (T11)
- test_cli_bug_reports_purge.py: test_output_has_no_ids_or_content (T12), test_usage_errors,
  test_default_is_a_dry_run, test_apply_prints_counts, test_failure_lines_and_owned_store_is_closed,
  test_apply_without_drive_keys_exits_one_and_dry_run_never_builds_a_store (T13),
  test_sweep_after_full_purge_has_nothing_to_do (T14)

### Checks (actual output summary)
- ruff check app tests migrations: All checks passed
- ruff format --check: 459 files already formatted
- mypy app: Success: no issues found in 219 source files
- new tests: 32 passed
- full pytest: 4668 passed in 1029 s
- alembic check: no schema change (not required)

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Ming (deployment repo): add the `bug-reports-purge` choice to `ops-org-admin-api` and decide a weekly cron (sweep first).
- Q2 default: `debt` follow-up for a guard against a wrong Google account / DB clock (Ext-1..3 in plan.md).
- Q3: the sweep refuses `--apply` when only orphans are left and every live file was purged (documented in deploy.md).
- No `make` target for the new command (the plan did not list the Makefile).
- A staff PATCH on one overdue report may wait up to ~15 s while its file is deleted (plan A5).

### Scope self-check
- Could the diff be smaller? No: one module, one CLI function, two enum members, docs and tests as planned.
- Diff size: see `git diff --stat` of the commit.
