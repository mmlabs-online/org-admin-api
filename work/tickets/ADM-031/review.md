## Attempt 1 — 2026-11-30
Verdict: PASS

### Checks (run by reviewer)
Local Postgres 16, no Docker; `TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/org_admin_test`.
- `uv run ruff check app tests migrations` — All checks passed!
- `uv run ruff format --check app tests migrations` — 459 files already formatted
- `uv run mypy app` — Success: no issues found in 219 source files
- `uv run pytest -q` (full) — 4668 passed, 2 warnings in 1051 s (main baseline 4636 + 32 new tests; matches impl-log)
- `uv run alembic check` (against a scratch DB at `upgrade head`, dropped afterwards) — No new upgrade operations detected
- `make lint` stays red only because of the kit-managed `.github/scripts/risk_tier.py`. That was already the case on main, and this diff does not touch the file (see Follow-ups).

### Acceptance criteria
- [x] AC1: attachments of reports done more than 90 days ago are deleted in Drive and marked; reopened or recent ones are kept. Evidence: `test_done_attachments_boundary` (90 d - 1 s and exactly 90 d kept, 90 d + 1 s deleted, row stays, report `updated_at` unchanged, one counts-only `SYSTEM_CLI` audit row with no target), `test_reopened_report_keeps_files_and_redone_restarts_the_clock`, `test_report_reopened_after_candidate_selection_is_kept`, `test_report_locked_by_another_session_is_skipped`. All pass. Code: `retention.py:56-61` (strict `<` predicate), `:115-125` (re-checked under `FOR NO KEY UPDATE OF bug_reports SKIP LOCKED`), `:236-267` (Drive first, then mark, then audit, then commit).
- [x] AC2: reports older than 365 days are deleted with their attachments. Evidence: `test_reports_older_than_365_days_deleted_with_attachments` (365 d ± 1 s; open, done, text-only and marked-only cases; cascade; two audit batches with `batch_size=2`), `test_old_report_with_failing_file_is_kept`. Code: `retention.py:139-159` (`MATERIALIZED` CTE, `SKIP LOCKED`, `NOT EXISTS` live file in SQL).
- [x] AC3: a dry run changes nothing, `--apply` does, and a Drive failure leaves the row for the next run and is counted. Evidence: `test_dry_run_changes_nothing`, `test_dry_run_transaction_is_read_only`, `test_default_is_a_dry_run`, `test_apply_prints_counts`, `test_drive_failure_on_one_of_three`, `test_drive_404_marks_the_row`, `test_phase_stops_on_auth_failed`, `test_phase_stops_after_three_unavailable`, `test_timeout_counts_as_unavailable`, `test_drive_not_configured`, `test_audit_failure_after_drive_delete_self_heals`, `test_apply_without_drive_keys_exits_one_and_dry_run_never_builds_a_store`.
- [x] AC4: no content, Drive ids or emails in output or logs. Evidence: `test_output_has_no_ids_or_content` checks for report ids, description sentinel, email, Drive ids and `@` across stdout, stderr, caplog at DEBUG and the audit JSON, on a run with one success and one failure. `test_failure_lines_and_owned_store_is_closed` checks that a DSN never reaches stderr. The CLI never prints `str(exc)` (`app/cli.py:944-947`). httpx/httpcore URL logging is already capped at WARNING in `drive.py:134-136`.
- [x] Scope (batched, summary counts only, audited like the existing purges): per-file `bug_report_attachments.purged` and per-batch `bug_reports.purged` audit rows are written in the same transaction as the change (`retention.py:256-267`, `:274-286`). There are no target or ids, only counts and cutoffs.
- [x] R8: checks above are green. No migration.
- [x] Q1–Q3 defaults that Ming approved: there is a separate `bug-reports-purge [--apply]` command and `cleanup` is unchanged. The runbook warns about a wrong Google account or a restored DB. The "sweep first" order and the sweep-refusal caveat are documented (`docs/deploy.md` new section; cross-reference in the sweep section). `test_sweep_after_full_purge_has_nothing_to_do` covers T14.

Ming verification after merge (from plan.md, not verified here):
- Add a `bug-reports-purge` choice to `ops-org-admin-api` in `mmlabs-online/deployment` and decide on a cron (weekly, after the sweep).
- Confirm the container used can reach both Postgres and Google (ADM-030b A4).
- In production: run a dry run, check the counts, then `--apply`.

### Issues
None.

### Rules (CLAUDE.md)
No violations found.
- R1: SQL is only in `BugReportRetentionRepository`, and the rules are in the service. There is no `HTTPException`, and the CLI only parses arguments, wires dependencies and prints.
- R2: no schema change. `alembic check` is clean.
- R4: each audit row is written in the same transaction as its mark or delete.
- R5/R11: the retention ages are code constants that cannot go below the floor (`cutoffs` raises `ValueError` below 90/365 or on a non-int). There are no new env keys, and output contains only counts, cutoffs and error codes.
- R7: every changed product, test and doc file is in the plan's file list. `work/` files are workflow files.
- R3/R6/R9: not applicable (CLI only, no endpoint).

Scope: the diff matches the plan's file table exactly. No High path is touched (no `migrations/`, `app/core/`, auth, tokens, sessions, RBAC, email or release).

### Blockers from review agents
None. The orchestrator copies these in, if any.

### Nits (do not block)
- `tests/test_bug_reports_retention.py` (T5): plan T5 listed a "disabled reporter" case, but none was added. The purge SQL never joins `users` (`retention.py:92-159`), so the code shows the rule is met. Adding one row with a disabled user would make the spec rule explicit.
- `test_apply_without_drive_keys_exits_one_and_dry_run_never_builds_a_store`: the name says the dry run never builds a store, but nothing asserts it, for example with a spy on `build_attachment_store`. The code makes this obvious (`app/cli.py:905-906`).
- `docs/adr/0023-bug-report-attachments.md` new note: "a report never outlives its file row" reads backwards. The intended invariant is that a report is never deleted while one of its files is still live in Drive, so a Drive file never outlives its row.
- `RetentionResult.files` comment (`retention.py:44`) is cut off mid-sentence ("files that would be").

### Follow-ups (out of scope)
- Kit-managed `.github/scripts/risk_tier.py` fails the locked ruff (`make lint` red on main). Fix it in spaceM `skills-library/project-kit`.
- `debt`: add a guard against the wrong Google account or wrong DB clock before the first production `--apply` (plan Q2, Ext-1..3).
- Add a `make bug-reports-purge` target, like `usage-events-purge`.
- Ming (deployment repo): add the workflow choice and a weekly cron, with the sweep before the purge.
