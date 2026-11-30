Status: BLOCKED

# Plan — ADM-031: Bug reports — retention purge

**Why BLOCKED:** three decisions need Ming (`## Blocking questions`). The plan is complete and assumes the defaults;
"theo mặc định" makes it READY. Build only after ADM-030b is merged.

## Scope summary
- `docs/spec-v1.md` §5.12 Retention (OQ29), l.190-194:
  - "**Attachments** are deleted (permanent Drive delete) **90 days after the report is marked done** (counted from
    `handled_at`; a reopen clears `handled_at`, so a reopened report keeps its attachments until it is done again)."
  - "**Reports** are deleted **365 days after creation**, whatever their state, together with any remaining attachments."
  - "Attachment metadata rows stay after their Drive file is deleted, with a **deleted marker**, until the report itself
    is deleted."
  - "Reports of a **disabled reporter stay** and follow the same retention."
  - "Retention runs as a scheduled purge (CLI / job)".
- l.216: "retention deletes remove the Drive file for good".
- ADR-0023 l.84-85: "ADM-031 sets `file_deleted_at` and deletes the Drive files on retention purge."
- `work/decisions.md`: nothing on this.

## Acceptance criteria → verification
| # | Criterion (ticket.md) | How the reviewer verifies it |
|---|---|---|
| 1 | "Attachments of reports done > 90 days ago are deleted in Drive and marked; reopened or recent ones are kept." | T1, T2, T3, T4 |
| 2 | "Reports older than 365 days are deleted with their attachments." | T5, T6 |
| 3 | "Dry-run changes nothing; `--apply` does; a Drive failure leaves the row for the next run and is counted." | T6, T7, T8, T9, T10, T11 |
| 4 | "No content, Drive ids or emails in output or logs." | T12 |
| 5 | Scope: "batched, summary counts only; audited like the existing purges." | T1, T5 (audit rows), T10 (audit failure) |
| 6 | R8 | `make check` green; `uv run alembic check` clean |

## Ming verification after merge
- Add a `bug-reports-purge` choice to `ops-org-admin-api` in `mmlabs-online/deployment`, and decide on a cron (same open
  decision as `cleanup` and `usage-events-purge`). Without one, the spec's "scheduled purge" depends on someone running
  it. Documented cadence: weekly.
- Confirm a container that reaches both Postgres and Google (ADM-030b A4).
- In production: dry run, check the counts, then `--apply`.
- Nothing is due before roughly 90 days after the first `done` report that has an image.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/modules/bug_reports/retention.py` (new) | `BugReportRetentionRepository` and `BugReportRetentionService` (shape of `usage/retention.py`) | AC1-AC3, R1 | no |
| `app/modules/audit/actions.py` (l.80-95) | `BUG_REPORT_ATTACHMENTS_PURGED = "bug_report_attachments.purged"`, `BUG_REPORTS_PURGED = "bug_reports.purged"` | R4 | no |
| `app/cli.py` (docstring l.18-26; constants l.138-141; dispatch l.307; new function after l.857) | Command `bug-reports-purge [--apply]` | Scope bullet 1 and 2 | no |
| `tests/test_bug_reports_retention.py` (new) | Service and repository tests | AC1-AC3 | no |
| `tests/test_cli_bug_reports_purge.py` (new) | CLI tests | AC3, AC4 | no |
| `docs/deploy.md` (new section after l.1052; one cross-reference in the sweep section l.1116-1138) | Runbook and schedule | Ticket technical note | no |
| `docs/adr/0023-bug-report-attachments.md` (l.84-85) | Dated note: delete in Drive first, mark second, under the report lock; a report never outlives its file row | Decision outlives the ticket | no |

`bug_reports/repository.py` (named in the ticket) is **not** touched: the purge SQL lives in a repository class in
`retention.py`, as in `usage/retention.py` and `join_requests/retention.py`. This also avoids a rebase on ADM-030b.
Predicted tier: **Medium**. No change to `app/core/`, `.env.example`, `drive.py`, `store.py` or `sweep.py`.

## Data model / migration
None. `file_deleted_at`, the cascade FK, `ix_bug_reports_created_at_id` and `ix_bug_report_attachments_report_id_created_at`
exist. `audit_log.action` is format-checked only; both new names match `^[a-z_]+(\.[a-z_]+)+$`.

## API contract
None. CLI only, no flag other than `--apply`:

| Case | stdout | Exit |
|---|---|---|
| Dry run | `bug_report_attachments: would delete <n> (done before <iso90> or created before <iso365>)`; `bug_reports: would delete <n> (created before <iso365>)`; `MSG_CLEANUP_DRY_RUN` | 0 |
| `--apply` | `bug_report_attachments: deleted <n>, failed <n>, pending <n>, skipped <n> (...)`; `bug_reports: deleted <n>, kept <n> (...)`; one line `drive errors: <code>=<n> ...` if any | 0, or 1 when failed + pending > 0 (fixed line `MSG_BUG_REPORTS_PURGE_INCOMPLETE` on stderr) |
| Settings, `DB_ECHO`, DB or any other error | fixed line on stderr (`MSG_BUG_REPORTS_PURGE_FAILED`: files already deleted stay deleted, run again) | 1 |
| Usage error | usage line on stderr, DB never opened | 64 |

`failed` = Drive refused this file; `pending` = not attempted (Drive off or phase stopped); `skipped` = the report was
locked, reopened or already purged when its turn came (not an error); `kept` = reports past 365 d still present at the end.

## Tests to write
`R` = `tests/test_bug_reports_retention.py`, `C` = `tests/test_cli_bug_reports_purge.py`. Real test Postgres
(`db_session`), `FakeDrive` with `GoogleDriveStore(drive_settings(), fake.transport)` and
`drive_mod._BACKOFF_BASE_SECONDS = 0`. Report rows as in `tests/test_bug_report_attachments_migration.py:48-65`,
backdated with SQL `now() - interval`, so a row can sit exactly on the cutoff (inside the fixture transaction `now()` is
constant). Patch `start_read_only` to a no-op for dry runs in `db_session`, as in `test_usage_events_retention.py:105-118`.

| # | Test (file › name) | Covers |
|---|---|---|
| T1 | R › `test_done_attachments_boundary` (90 d - 1 s kept, exactly 90 d kept, 90 d + 1 s deleted in Drive and marked; row stays; `updated_at` of the report unchanged; audit row per file: `SYSTEM_CLI`, counts only, no target) | AC1, R4 |
| T2 | R › `test_reopened_report_keeps_files_and_redone_restarts_the_clock` | AC1 |
| T3 | R › `test_report_reopened_after_candidate_selection_is_kept` (store subclass: the first `delete` reopens the second candidate report; its file has 0 deletes, `skipped == 1`) | AC1, race |
| T4 | R › `test_report_locked_by_another_session_is_skipped` (committed data and second session with `FOR NO KEY UPDATE`, `asyncio.wait_for`, cleaned up by id; pattern `test_usage_events_retention.py:188-211`) | AC1, race |
| T5 | R › `test_reports_older_than_365_days_deleted_with_attachments` (boundary 365 d ± 1 s; open, done, disabled reporter, text-only, and all-files-already-marked cases; Drive file gone; one `bug_reports.purged` row per batch; `batch_size=2` gives several) | AC2 |
| T6 | R › `test_old_report_with_failing_file_is_kept` (its rows too; second run completes) | AC2, AC3 |
| T7 | R › `test_drive_failure_on_one_of_three` (`rejected` for one: 2 marked, 1 live, failed 1, phase continues; a second run completes). Also parametrized: a Drive 404 marks the row | AC3 |
| T8 | R › `test_phase_stops` (`auth_failed` after one file; 3 consecutive `unavailable`; timeout (patched to ~0.05 s) counts as `unavailable`; rest is pending) | AC3 |
| T9 | R › `test_drive_not_configured` (text-only and fully-marked reports purged, file-bearing report kept, pending counted, 0 Drive requests) | AC3 |
| T10 | R › `test_audit_failure_after_drive_delete_self_heals` (row still live after rollback; rerun gets 404, marks once, one audit row) | AC3, AC5 |
| T11 | R › `test_dry_run_changes_nothing` (0 Drive requests, no marks, no deletes, no audit rows) and `test_dry_run_transaction_is_read_only`; `test_cutoffs_refuse_below_the_floor`; `test_delete_batch_respects_limit_when_subquery_rescanned` (`tests/purge_plan.py`) | AC3, BUG-001 |
| T12 | C › `test_output_has_no_ids_or_content` (sentinel description, email, Drive id, report id and DSN absent from stdout, stderr, `caplog` at DEBUG and audit JSON; run with one success and one failure) | AC4 |
| T13 | C › `test_exit_codes_and_usage` (default is a dry run; `--dry-run`, `--app x`, `--help` and abbreviations exit 64 with `_never` scope; incomplete run exits 1; `OperationalError` with a DSN prints the fixed line; `DB_ECHO` refused; the owned store is closed) | AC3, AC4 |
| T14 | C › `test_sweep_after_full_purge_has_nothing_to_do` (purge everything, then `attachments-sweep --apply`: 0 candidates, exit 0, no refusal) | ADM-030b Q2 interaction |

## Approach
1. **Repository** (`retention.py`). Constants in code, no env keys: `ATTACHMENT_DAYS = 90`, `REPORT_DAYS = 365`,
   `BATCH_SIZE = 500`, `DRIVE_TIMEOUT_SECONDS = 15.0`, `MAX_CONSECUTIVE_UNAVAILABLE = 3`.
   - `start_read_only()`, `set_lock_timeout()` (`SET LOCAL lock_timeout = '2s'`), `commit()` as in `usage/retention.py`.
   - `cutoffs(attachment_days, report_days)`: both on the DB clock in one statement; `ValueError` below 90 / 365
     (`type(x) is int`, like `usage/retention.py:37`).
   - `due(c90, c365)`: the shared predicate `file_deleted_at IS NULL AND (handled_at < c90 OR created_at < c365)` of the
     report. `handled_at` alone is enough (CHECK `handled_iff_done`). Strict `<`.
   - `count_due_files`, `count_old_reports` for the dry run and for `kept`.
   - `due_attachment_ids()`: ids only, ordered by attachment id, read once. A pre-collected list, never "first N still
     live", so a failing file cannot loop.
   - `lock_due(attachment_id, c90, c365) -> file_id | None`: one SELECT of the column `drive_file_id` joined to
     `BugReport`, with the **full predicate repeated**, `with_for_update(of=BugReport, key_share=True, skip_locked=True)`
     (`FOR NO KEY UPDATE`, the same lock a reopen takes: `repository.py:325-332`, `staff_service.py:133`). `None` means
     skipped. Column tuple only, never an ORM entity; never `description`, `page_url`, `user_agent` or users.
   - `mark_deleted(attachment_id)`: `UPDATE ... SET file_deleted_at = now() WHERE id = :id AND file_deleted_at IS NULL`.
     Does not touch `bug_reports` (`updated_at` is the ETag).
   - `delete_report_batch(c365, batch)`: `MATERIALIZED` CTE as in `usage/retention.py:57-70`, `FOR UPDATE SKIP LOCKED`,
     with `NOT EXISTS (attachment of this report with file_deleted_at IS NULL)` **in SQL**. Attachment rows go by cascade.
2. **Service**, file phase. Compute both cutoffs, `commit()`, collect ids, `commit()`. Per attachment, one short transaction:
   `set_lock_timeout` → `lock_due` → `store.delete(file_id)` inside `asyncio.timeout(DRIVE_TIMEOUT_SECONDS)`
   **while holding the report lock** → `mark_deleted` → audit row → `commit`.
   - `DriveError` or `TimeoutError` (counts as `unavailable`): `rollback`, count by code, go on.
   - Stop the phase at once on `auth_failed` / `not_configured`; stop after 3 consecutive `unavailable` / `rate_limited`;
     a success or any other code resets the counter. Everything not attempted is `pending`.
   - Any other exception: let it propagate (the CLI prints the fixed line); files already committed stay marked.
   - If `not store.configured`: skip the phase, all due files are `pending`.
   - Comment why the lock spans the Drive call: without it a report reopened between check and delete loses files for good.
3. **Service**, report phase (always runs, also after a stopped file phase): loop `set_lock_timeout` → batch delete →
   audit row if > 0 → `commit`, until a short batch. Then `count_old_reports` for `kept`.
4. **Audit** (R4, same transaction as the DB change; `AuditContext.NONE`, `SYSTEM_CLI`, no target):
   - `bug_report_attachments.purged` `{cutoff_done, cutoff_created, deleted: 1}` per file;
   - `bug_reports.purged` `{cutoff, retention_days: 365, deleted}` per batch.

   No write-ahead rows like ADM-030b's are needed: the row is the durable intent. A crash after the Drive delete leaves
   the row live, and the next run gets a 404 (success) and marks it.
5. **CLI.** `_bug_reports_purge`, copied from `_usage_events_purge` (l.818-857): `allow_abbrev=False`,
   `add_help=False`, `--apply` only, `_cli_cleanup_scope`, never `str(exc)`. `amain` passes `attachment_store` and
   `drive_transport`. On `--apply` without an injected store: `build_attachment_store(settings, transport)`, closed in
   `finally` (as `_attachments_sweep` l.903-949). A dry run never builds a store. `cleanup` is untouched.
6. **Docs.** `deploy.md`: what is deleted and when, counts-only output, exit codes, weekly cadence with **sweep first,
   then purge** (the sweep's overlap guard then has live files to match), run where Google and Postgres are both
   reachable, dry run first. Warnings: after a DB restore check before `--apply` (a report reopened after the dump looks
   done); never production Drive keys with a cloned database; decide about old files before changing the Google account
   or OAuth client (Q2); purged text survives in DB backups. ADR-0023 note.
7. **Rules.** R1: SQL in the repository class, rules in the service, no `HTTPException`. R2: no schema change. R4: step 4.
   R5/R11: counts, cutoffs and codes only. R7: nothing outside the file list.

## Specialist input used
| Item | Decision |
|---|---|
| DB 1, 2, 8; Security F9, R7 | Adopted: no migration, cascade, count failures, no ids |
| DB 3, 5; Security F1, R1 | Adopted: re-check under `FOR NO KEY UPDATE SKIP LOCKED`, Drive delete first, mark second, lock held across the call |
| DB 5 per-report transaction vs Security R1 per-file | Security adopted: the lock spans one call (at most 15 s), and a reopen between files saves the rest |
| DB 4, Security F8 (upload race) | Not reachable (upload window at most 24 h); no extra code |
| DB 6, Security R2 | Adopted: `NOT EXISTS` in SQL, report stays if a file fails |
| DB 7 (100 reports, seen-set) | Adapted: pre-collected id list, report batches of 500, no per-run cap |
| Security F2, R3 (constants, separate command) | Adopted; the separate command is **Q1** |
| Security R4, R5, R6, R8, R9, R10 | Adopted |
| Security Ext-1, Ext-2, Ext-3 | Not in this plan, **Q2** |
| Security Ext-4 `--max-deletes` | Rejected: the existing purges have none, and it would leave overdue PII |
| Security open question 4 (report ids in audit) | Counts only: the ticket says "audited like the existing purges" |

## Assumptions
- A1. **Builds on ADM-030b** (not merged, its own Q1-Q3 unanswered). Parts relied on: its contract A3 (Drive first, then
  mark or delete; unreferenced = row missing or `file_deleted_at` set), its `amain` wiring of `session_scope`, its rewritten
  `deploy.md` sweep section, its A4 (where to run). Its Protocol, `DbReferenceChecker` and `SweepRecorder` are neither used
  nor changed. If Ming declines its Q2, drop the "sweep first" reason and the guard mention in docs; T14 stays valid.
  If Q3 is declined, nothing here changes. Nothing here depends on its Q1.
- A2. **Check of ADM-030b's Q2 overlap guard after a purge** (it fires only with candidates left and no listed, aged file
  matching a live row):

  | State after a purge | Sweep `--apply` |
  |---|---|
  | No orphans (the normal case; purged files are no longer listed) | 0 candidates, guard not reached, exit 0 (T14) |
  | Orphans, and at least one live aged file | runs normally |
  | Orphans, but every live file purged (or only files younger than the grace period) | **refused**, until one new upload is older than the grace period; the dry run still lists them |
  | Purge partly failed (row live, file still there) | counts as overlap, runs normally |
  | Crash between Drive delete and mark (row live, file gone) | not listed, so neither candidate nor overlap; the next purge heals it |

  So the guard does not break normal operation, and it fails closed. The third row is the only cost (**Q3**).
- A3. The 365-day rule counts from `created_at` and includes open reports (spec l.191). The 90 days restart on a new `done`.
- A4. Drive not configured: reports without live files are still purged (missing keys must not extend text PII); reports
  with live files stay and the run exits 1.
- A5. A staff PATCH on one report may wait up to about 15 s while its file is being deleted. Rare (an overdue report).
  `idle_in_transaction_session_timeout` on the server was not checked; below 15 s the commit could fail, healed by the
  next run's 404.
- A6. Hotspots: `app/cli.py`, `audit/actions.py` and `docs/deploy.md` are shared with ADM-030b (line numbers here are
  pre-030b). No `IN_PROGRESS`/`REVIEW`/`DONE` ticket besides it shares these files (ADM-007 does not). ADM-049
  (staff delete) and ADM-055 (video) will meet `retention.py` later; a video in the same table needs no change.
- A7. Deploying changes nothing until someone runs `--apply`.
- Follow-ups (not in this diff): Q2 guard if declined; a cron.

## Blocking questions
**Q1. Separate command instead of extending `cleanup`?** The ticket says "extend the cleanup CLI" and "dry-run by default".
`cleanup` applies by default and only accepts `--dry-run`, so both cannot hold without either changing `cleanup` for the
ops workflow or making every existing `cleanup` run delete Drive files for good.
- **Default: new command `bug-reports-purge [--apply]`**, the shape of `usage-events-purge`; `cleanup` unchanged.
- Alternative: add it to `cleanup` (applies by default), or flip `cleanup` to dry-run by default (breaks the ops workflow).

**Q2. Guard against the wrong Google account or a wrong DB clock (scope extension)?** `store.delete` treats a Drive 404 as
"already gone". With another account or OAuth client configured, every file most likely answers 404 (not verified), so the
run would mark everything deleted while the images stay in the old account.
- **Default: no code, runbook warning plus a `debt` follow-up.** The marks do not hide the images for good: back on the
  old account, the ADM-030b sweep sees marked rows as unreferenced and can delete those files.
- Alternative (a), Ext-1: before the first delete, require at least one live row's file in the Drive listing (about 25
  lines). Not recommended: after a crash or manual deletion, when no live row's file remains, the run refuses forever,
  and the 365-day delete of those reports is stuck too, which breaks the self-healing above.
- Alternative (b), Ext-2: `store.delete` returns a bool and the output shows "already absent: n" (about 15 lines; touches
  `drive.py`, the Protocol and the fakes). Detects, does not prevent.
- Alternative (c), Ext-3: refuse `--apply` when DB and host clocks differ by more than 5 minutes (about 4 lines); can be
  added to any answer.

**Q3. Accept the sweep's refusal when only orphans are left (A2, third row)?** An orphan screenshot in a dormant store can
then stay until the next upload is 48 h old, so it can outlive the retention period.
- **Default: accept, no code.** The runbook orders sweep before purge, and the next upload clears it.
- Alternative: relax the ADM-030b guard (for example "pass if the table has any row, live or marked"). It is weaker
  against a wrong database and belongs in ADM-030b's diff, so it must be answered together with that plan's Q2.

## Split proposal
None. Estimate: about 210 product lines (retention 150, CLI and actions 60) and about 210 test lines, so at the guide of
about 400, plus about 45 lines of docs. The two retention rules share the predicate and the store handling, and splitting
would save only about 30 product lines. If Q2 (a) or (b) is taken, ship it as a follow-up ticket (ADM-031b) merged before
the first production `--apply`, so this one stays Size S.
