# Security consult: ADM-031 retention purge (read-only)

AC1-AC4 are the ticket's acceptance criteria in order. "Ext" means beyond the ticket text.

## Findings

**F1 (High, design): reopen race.** Reopen takes `FOR NO KEY UPDATE` on the report and clears `handled_at` (`app/modules/bug_reports/staff_service.py:133,152-158`; `repository.py:325-332`). A purge that selects candidates and later calls Drive without re-checking under that lock can permanently delete the files of a report reopened meanwhile (breaks AC1, spec l.190). Marking first would also break AC3, because a Drive failure would leave a row already marked.

**F2 (High, design): cascade can hide undeleted files.** `bug_report_attachments.report_id` is `ON DELETE CASCADE` (`models.py:142-149`). Deleting a 365-day report while a live file remains loses the only file id. Only the sweep could recover it, and the sweep is manual and may refuse (ADM-030b Q2 guard). The row must outlive its file (AC2, AC3, A3).

**F3 (Medium-High): a Drive 404 counts as success** (`attachments/drive.py:533-539`).
- This is correct for retries.
- With another Google account or OAuth client configured, `drive.file` most likely returns 404 for every file (not verified here). The run would then mark everything deleted and remove reports, while the PII stays in the old account. The sweep cannot see it there either.
- The caller cannot tell "already gone" from "not visible".

**F4 (Medium): "extend the cleanup CLI" conflicts with "dry-run by default".** `cleanup` applies by default and only accepts `--dry-run` (`app/cli.py:728-759`; `docs/deploy.md:970,1004`). Adding the purge there would make every existing `cleanup` invocation delete Drive files for good. A global flip would break the ops workflow. The right precedent is `usage-events-purge [--apply]` (`app/cli.py:818-857`).

**F5 (Medium): where it runs.** `deploy.md:1010,1047,1138` use the `migrate` service, which may have no route to Google (ADM-030b A4). The purge needs both Postgres and Drive.

**F6: audit is easier here than for the sweep.** The row is the durable intent. If the process dies after the Drive delete and before the commit, the row stays live, the next run gets a 404 (success), and the mark and audit commit then. R4 "same transaction" holds for the DB change, so ADM-030b's started/finished write-ahead rows are not needed.

**F7: clock.** Existing purges use one DB-clock cutoff per run plus a repository floor (`usage/retention.py:35-42`). `handled_at` is the DB clock (`staff_service.py:154`). A note edit does not change it (`triage.py:40-47`). There is no cross-check against a wrong DB clock.

**F8: upload race not reachable.** The upload window is at most 24 h (`core/config.py:89`), so no upload can target a 365-day report. Uploads to done reports are rejected under the lock (`service.py:341-346`).

**F9: existing hygiene holds.**
- The CLI engine uses `hide_parameters=True`, and fixed error lines never print `str(exc)`.
- Drive logs carry only op, code, status and attempt (`drive.py:118-121`).
- httpx loggers are raised to WARNING (`drive.py:134-136`).
- `DriveError.__str__` is the code only.
- None of the planned audit keys match `_FORBIDDEN_KEY` (`audit/service.py:28`).

## Recommendations

**R1 (AC1, AC3; F1): one short transaction per file, delete first, then mark.**
1. `SET LOCAL lock_timeout = '2s'`. Lock the report with `FOR NO KEY UPDATE SKIP LOCKED` (same strength as reopen).
2. In the same locked query, re-check the full predicate: (`status='done' AND handled_at < cutoff90`) OR `created_at < cutoff365`. Also require the attachment's `file_deleted_at IS NULL`. Use column tuples or `populate_existing`, never a cached ORM row.
3. `store.delete(file_id)` while holding the lock, inside a short `asyncio.timeout` (proposed 15 s, against the 45 s default at `drive.py:39`). A timeout counts as `unavailable`. If Drive did delete the file, the next run's 404 resolves it.
4. Set `file_deleted_at = now()` guarded by `IS NULL`, write the audit row, commit.
- Cost: a concurrent PATCH on that one report waits at most about 15 s. Use per-file rather than per-report transactions, so a reopen between files saves the remaining ones.
- Do not bump `bug_reports.updated_at` (it is the ETag).

**R2 (AC2; F2): delete a report only when it has no live file.** In a separate batch: `DELETE ... WHERE created_at < cutoff365 AND NOT EXISTS (attachment with file_deleted_at IS NULL)`. Use the BUG-001-safe `MATERIALIZED` CTE with `FOR UPDATE SKIP LOCKED` (`usage/retention.py:57-70`) and write the audit summary in the same transaction. The `NOT EXISTS` belongs in SQL, not only in Python. A report whose file failed stays for the next run.

**R3 (scope bullet 2; F4): separate command `bug-reports-purge [--apply]`.**
- `allow_abbrev=False`, no age or force flags.
- Retention as module constants (90/365), with the floor re-checked in the repository (`ValueError` below it). No env keys: they are not required, and `app/core/config.py` and `.env.example` are High paths.
- Leave `cleanup` untouched.

**R4 (AC3): dry run.** `SET TRANSACTION READ ONLY`, counts only, never builds or calls the Drive store, works with Drive unconfigured.

**R5 (AC3): Drive unconfigured or failing on `--apply`.**
- Unconfigured: touch no live file and no report that still has one. Reports without live files (text-only or fully marked) are still purged, so missing Drive keys do not extend text PII. Count the remaining files as pending. Exit 1 with a fixed line only if something is pending, otherwise 0. Check `store.configured` explicitly.
- Stop the file phase at once on `auth_failed` or `not_configured`. Stop after 3 consecutive `unavailable`/`rate_limited` failures, to avoid N x 15 s. Continue past a per-file `rejected`/`invalid_input`, so one bad file does not block the rest.
- Iterate by keyset or a pre-collected id list, never "first N still live" (a failing row would loop forever).
- Exit 1 whenever failed or pending is above 0, so a scheduler notices.
- Non-`DriveError`: roll back, fixed line, exit 1. Files already committed stay marked.

**R6 (R4; "audited like the existing purges"):** `SYSTEM_CLI`, `AuditContext.NONE`, counts only.
- `bug_report_attachments.purged` `{cutoff_done, cutoff_created, deleted}` in each file transaction (`deleted: 1`).
- `bug_reports.purged` `{cutoff, retention_days, deleted}` per report batch.
- No target or report ids, matching `usage_events.purged`. An audit failure rolls back the mark or the delete.
- No row on a dry run or when nothing was deleted.

**R7 (AC4): output.** Counts, cutoffs and `DriveErrorCode` values only: files deleted / failed / pending, reports deleted / kept. No report, attachment or user ids and no app keys. The dry run adds `MSG_CLEANUP_DRY_RUN`. Select only `id`, `report_id` and `drive_file_id`; never load `description`, `page_url`, `user_agent` or users.

**R8 (F7): cutoffs.** Compute both once, on the DB clock, then commit. Strict `<`, so exactly 90 d or 365 d is kept.

**R9 (docs, F5):** in `docs/deploy.md`:
- Run where Google and Postgres are both reachable (same place as ADM-030b A4).
- Dry run first.
- After a DB restore, no `--apply` until checked: a report reopened after the dump looks done, and its deletes are permanent.
- Never combine a cloned production DB with production Drive keys elsewhere.
- Changing the Google account or OAuth client requires a decision about the old files first (F3).
- Purged text survives in DB backups (existing note, l.938).

**R10 (tests, R8):**
- Boundary at exactly 90 d and 365 d, and 1 s either side.
- Done, then reopened, then done again restarts the 90 days.
- Reopen between candidate selection and lock (fake store hook or second session): file kept, 0 Drive deletes.
- Report row locked by another session: skipped, not deleted.
- Drive 500 on 1 of 3 files: 2 marked, 1 live and counted, exit 1; a second run completes.
- 404 marks the row. Crash or audit failure after the Drive delete, then rerun: marked once, one audit row.
- 365-day report with a failing file is kept with its rows. An open 365-day report is deleted, and so is a report whose files are all already marked.
- Drive unconfigured: text-only reports purged, file-bearing ones kept, exit 1.
- `auth_failed` stops after one call. Three consecutive `unavailable` stop the phase.
- Dry run: read-only, 0 Drive requests, no audit rows.
- Sentinel description, email, Drive id and DSN absent from stdout, stderr, `caplog` at DEBUG and audit JSON.
- `DB_ECHO` refused; usage errors exit 64 without opening the DB.

**Ext-1 (F3; decide together with ADM-030b Q2):** before the first delete on `--apply`, list Drive and require at least one live row's file to be listed; otherwise refuse the file phase only. Reuse ADM-030b's `live_files` query without widening its Protocol. Still call `delete` on files that are not listed (trashed files are not listed). Deadlock case: every live file was removed by hand.
**Ext-2 (cheaper alternative to Ext-1):** make 404s visible ("already absent: n") by having `store.delete` return a bool. This touches `drive.py`, the Protocol and the fakes.
**Ext-3:** refuse `--apply` if DB and host clocks differ by more than 5 min (about 4 lines).
**Ext-4:** `--max-deletes` cap like the sweep. Not recommended: the existing purges have none, and it can leave overdue PII.

## Risks
- Deletes are permanent. Residual risk is F3 (wrong account) and a wrong DB clock, unless Ext-1 and Ext-3 are taken.
- A transaction stays open during a Drive call. If the server's `idle_in_transaction_session_timeout` is below 15 s, the commit fails after the delete; it recovers through the 404 on the next run. The server setting was not checked.
- `SKIP LOCKED` can end a run early. Rerunning is safe.
- Orphans (Drive files without a row) outlive the report until the sweep runs. Once every live file is purged, ADM-030b's overlap guard makes the sweep refuse (its documented cost).
- Without a schedule, the retention promise (spec l.194) depends on someone running it.
- A3 (delete the file first, then mark or delete the row) is confirmed sound; R1 and R2 implement it.

## Open questions (with defaults)
1. Separate `bug-reports-purge [--apply]` command instead of inside `cleanup`? Default: yes (F4).
2. Drive unconfigured: purge text-only reports and keep file-bearing ones past 365 d with exit 1? Default: yes.
3. Wrong-account guard: Ext-1, Ext-2, or docs only? Default: Ext-1 if ADM-030b Q2 is accepted, otherwise docs only plus a follow-up.
4. Audit: counts only, or report ids as erasure evidence? Default: counts only.
5. Schedule: default is a documented manual run, with a cron as an owner decision in the deployment repo (as for `cleanup` and `usage-events-purge`). Ming also confirms the execution container (A4) and adds the ops-workflow choice, so the ticket's "Needs Ming: —" should change.
