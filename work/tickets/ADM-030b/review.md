## Attempt 1 — 2026-11-30
Verdict: PASS

### Checks (run by reviewer)
Environment: no Docker, local Postgres 16; `TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/org_admin_test`.
`make lint` is red on main only because the locked ruff flags the kit file `.github/scripts/risk_tier.py` (untouched by this diff), so lint ran on the project dirs.
- `uv run ruff check app tests migrations` — All checks passed!
- `uv run ruff format --check app tests migrations` — 456 files already formatted
- `uv run mypy app` — Success: no issues found in 218 source files
- `uv run pytest -q` (full) — 4636 passed, 2 warnings in 1038.48s (baseline on main 4614; both warnings come from unrelated, pre-existing files: `test_app_org_invitations.py:153` SAWarning, `pty.py` DeprecationWarning). Matches impl-log (4636 passed).
- `uv run alembic check` — not applicable: the diff does not touch `migrations/` or models.
- Reviewer script (scratchpad, not in the repo): the real `_cli_cleanup_scope` against the test DB, FakeDrive with 3 aged orphans, root logger at DEBUG. Dry run exit 0 with the no-overlap note; `--apply` exit 1 `--apply refused: no listed file matches an attachment row`; 0 deletes; no Drive id in stdout, stderr or logs.

### Acceptance criteria
- [x] Dry run lists only unreferenced files older than the grace period; `--apply` deletes exactly those (fake Drive tests). Evidence: `tests/test_attachments_sweep_db.py::test_dry_run_lists_only_old_unreferenced`, `::test_apply_deletes_exactly_the_candidates`, `::test_row_committed_after_listing_keeps_its_file`; `tests/test_attachments_sweep.py::test_boundaries` (exactly the grace is a candidate, 1 s younger is not; exactly `max_deletes` is deleted). All pass.
- [x] A Drive file whose attachment id exists but with a different file id is treated as unreferenced. Evidence: `::test_same_attachment_id_other_file_id_is_deleted_live_file_kept[True/False]` (both listing orders, the live file survives) and `::test_two_files_one_attachment_id_no_row_both_listed`; `sweep.py` keys `old` by `file_id`.
- [x] A reference-check failure aborts with nothing deleted. Evidence: `::test_checker_failing_on_second_chunk_deletes_nothing` (chunk 1, second SELECT fails), `tests/test_cli_attachments.py::test_sweep_db_unreachable_refuses[False/True]` (`OperationalError` with a DSN: exit 1, `MSG_SWEEP_CHECK_FAILED`, no DSN/SQL/traceback), `tests/test_attachments_sweep.py::test_checker_error_aborts_without_deletes`.
- [x] No Drive ids in CLI output or logs. Evidence: `test_cli_attachments.py::test_sweep_output_has_no_drive_ids` (stdout, stderr, `caplog` at DEBUG), `::test_apply_writes_started_and_finished_rows` (no Drive id in the audit `changes`), and the reviewer script above for the real DB scope. `_cli_cleanup_scope` keeps `hide_parameters=True` (`app/cli.py:266-268`).
- [x] Scope bullet 3: rows with `file_deleted_at` set do not protect their file. Evidence: `::test_file_deleted_at_row_does_not_protect_its_file`; `repository.py` `live_files` filters `file_deleted_at.is_(None)`.
- [x] Scope bullet 2: dry-run default, 24 h floor, `--max-deletes`, owner marker kept. Evidence: `test_grace_floor`, `test_max_deletes_aborts_before_deleting`, `test_sweep_grace_floor_and_usage`, `test_sweep_max_deletes_aborts`, `test_list_files_pages_and_filters` pass; `drive.py` is unchanged.
- [x] [Q1] Mismatch kept and counted: `::test_live_file_id_with_other_attachment_id_is_kept_and_counted`.
- [x] [Q2] Overlap guard: `::test_apply_refused_when_no_listed_file_matches_a_row`, `::test_overlap_with_one_live_file_allows_apply`.
- [x] [Q3] Write-ahead audit: `::test_started_row_failure_deletes_nothing`, `::test_apply_writes_started_and_finished_rows`, `::test_drive_failure_on_second_delete_records_deleted_1`, `::test_non_drive_exception_records_partial_count`, `::test_dry_run_and_zero_candidates_write_no_audit_row`, `::test_finished_row_failure_exits_1_after_printing_the_deleted_lines`.
- [x] R8: checks green (above).

Ming verification after merge (carry to the PR):
- After M-1 (Drive keys in production) and a deploy: run a dry run in production and check that the count is plausible, then `--apply`. Before the first run, confirm that the `org-admin-api` container can reach both Google and Postgres (A4; `docs/deploy.md` sweep section).

### Issues
None.

### Rules (CLAUDE.md)
No violations found.
- R1: SQL only in `BugReportAttachmentRepository.live_files`; `attachments/sweep.py` imports no ORM; the adapter `bug_reports/attachment_sweep.py` goes through the repository and `AuditLogger`.
- R2: no schema change.
- R4: two counts-only audit rows, written ahead of the deletes. The deviation from "same transaction" is recorded in the ADR-0018 §8 amendment, as approved in Q3.
- R5/R11: no ids, DSN or exception text in output (`from None` everywhere; tests check for leaks).
- R7: every changed file is in the plan's file list; `Out-of-plan files: None` is accurate.

### Blockers from review agents
None. This file had no `security-review.md` when I wrote it; the orchestrator adds any findings.

### Nits (do not block)
- `tests/test_cli_attachments.py` `test_sweep_usage_and_not_configured_never_open_the_db`: the `# type: ignore[call-arg]` sits on the `session_scope=_never,` line, but the call it is meant for is `Settings(_env_file=None)` on the line above. This is harmless while mypy runs on `app` only.
- `tests/test_attachments_sweep_db.py::test_live_files_chunks` sets `repo_mod.LIVE_FILES_CHUNK` by hand with try/finally; `monkeypatch.setattr` (as in T9) would be simpler.
- Plan T12 asked to extend `test_sweep_output_has_no_drive_ids` to the DB checker; it still uses the fake checker. The reviewer script covers the DB path for this attempt.
- `app/cli.py` `_attachments_sweep`: with an injected `checker` and no `session_scope`, no recorder is built (test seam only, noted in impl-log).

### Follow-ups (out of scope)
- F-a, F-b, F-c from plan.md (commit-ack loss in `_record`; `app_key` validation and `repr=False` on `StoredFile.file_id`; catch non-Drive exceptions in the delete loop and print the partial list; DB-clock floor).
- Kit-managed `.github/scripts/risk_tier.py` fails the locked ruff, so `make lint` is red on main. Fix it in spaceM `skills-library/project-kit`.
- ADM-031 and ADM-055 plans: record contract A3 (delete the Drive file first, then mark or delete the row) and A5 (video files must live in `bug_report_attachments` or the checker must be extended).
