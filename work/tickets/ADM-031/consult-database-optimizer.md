ADM-031 database consult (read-only)

## Findings

1. **No migration is needed.**
   - `bug_report_attachments` has `file_deleted_at` and a `created_at` default (`migrations/versions/20261120_d7a3f5b2e801_adm030_bug_report_attachments.py:35-41`). It has FK `report_id` -> `bug_reports.id` with `ondelete="CASCADE"` (`:55-60`). It also has `uq(drive_file_id)` and `ix(report_id, created_at)` (`:62-69`).
   - `bug_reports` already has `ix_bug_reports_created_at_id (created_at, id)` (`models.py:62`). That serves the 365-day query.
   - There is no index on `handled_at`, and none is needed. The table is small, because uploads are capped per report, per day and per open report. A seq scan or an `app_id`/`status` index scan on `status='done'` is fine for a daily batched CLI.
   - A partial index on `handled_at WHERE status='done'` would only help if the table grows past hundreds of thousands of rows. It would also make the ticket High tier (migration). I advise against it.
   - The CHECK `(status='done') = (handled_at IS NOT NULL)` (`models.py:45`) means `status='done'` and `handled_at IS NOT NULL` are interchangeable in predicates. Use `handled_at < cutoff` and ignore status.

2. **The cascade does the row delete.**
   - `DELETE FROM bug_reports WHERE id = ANY(...)` removes attachment rows through the FK, and `ix(report_id, ...)` serves that.
   - Rows can only be deleted after their Drive files are gone, or the sweep catches the leftovers (see 5). Fetch the attachment rows before the delete, because the cascade removes the evidence.
   - Audit rows with `target=(BUG_REPORT, id)` carry no FK to reports (the existing purges use the same pattern), so they are unaffected.

3. **Reopen race (90-day rule).**
   - Staff `update()` locks the report with `FOR NO KEY UPDATE` (`repository.py:325-332`, `staff_service.py:133`), then sets `handled_at=NULL` and `status='open'` in one UPDATE.
   - The purge must therefore do its decision work under a lock on the same row. In each batch transaction, run `SELECT id FROM bug_reports WHERE handled_at < :cutoff AND id = ANY(:ids) FOR NO KEY UPDATE SKIP LOCKED`, and re-evaluate the predicate in that statement. A report that was reopened, or is locked by staff, drops out or is skipped until the next run.
   - Compute `:cutoff` once per run as `now() - interval '90 days'` (DB clock; the module uses `func.now()` elsewhere).
   - After the reopen is committed, `handled_at` is NULL, so the predicate is false. If the purge saw the row first, the reopen waits on the lock.
   - Do not hold this lock across Drive calls (see 5).

4. **Upload race.**
   - `_record` runs `lock_report` (`FOR NO KEY UPDATE`) and requires `status == open` (`service.py:341-346`). So a done report cannot gain attachments.
   - The upload window is at most 86400 s (`config.py:89`; default 900 s), so a 365-day-old report cannot get an upload either.
   - A reopened report within the window can upload again. Its already-purged rows stay marked, and new rows are fresh. That matches the ticket ("a reopened report keeps them until done again").
   - A report `DELETE` needs a stronger lock than `NO KEY UPDATE`, so it serializes with an in-flight `_record`. Drive creates the file first, then tx2 finds no report, raises `AttachmentUploadDeniedError` and discards the file (`service.py:342-343,369-372`). That is consistent with the sweep contract.

5. **Interleaving with Drive deletes (follows ADM-030b A3: Drive first, DB second).**
   - Per attachment, in this order:
     - (a) A short tx selects and locks the candidate rows (`file_deleted_at IS NULL`) and returns `(attachment_id, drive_file_id)`. Commit it, and release the connection before Drive calls (the pattern at `repository.py:151-153`).
     - (b) Call `store.delete(file_id)` outside any transaction. A 404 is already treated as success (`drive.py:533-539`).
     - (c) A second short tx runs `UPDATE ... SET file_deleted_at = now() WHERE id = ANY(:ok_ids) AND file_deleted_at IS NULL`.
   - The reopen window between (a) and (c) matters. A report reopened after (a) but before (b) loses its images, although the ticket says they should be kept.
   - Fix options: re-lock the report and re-check `handled_at < cutoff` in tx (c). That narrows the window but does not close it, since Drive is already deleted. Or lock the report row across the Drive delete for that one report, with a few ids per batch and a short lock-wait. The second option is exact, and contention is rare (staff touching a 90-day-old report).
   - Recommendation: use per-report processing. Open a tx, `FOR NO KEY UPDATE SKIP LOCKED`, re-check `handled_at`, delete the report's few (max `MAX_ATTACHMENTS_PER_REPORT`) Drive files, mark them, commit. Hold the lock for a few Drive calls only. Add a `statement_timeout` or `lock_timeout` at the session level for the CLI scope. Do not batch hundreds of reports under a single transaction with Drive calls inside.
   - If Drive fails for a file, leave its row unmarked and count it. Mark only the successes, so the next run retries.
   - If (c) fails after Drive succeeded, the row has an id whose file is gone. The next run's Drive delete hits 404 and is a success, so it self-heals. There is no leak, and the sweep does not delete live rows.

6. **365-day rule.**
   - Select report ids with `created_at < now() - interval '365 days' ORDER BY created_at, id LIMIT :batch` (uses `ix_bug_reports_created_at_id`). For each report, process attachments as in 5 for rows with `file_deleted_at IS NULL`.
   - Then delete the report only if every attachment is marked or has no row. A report with a Drive failure stays, so the files are not orphaned with no reference.
   - If you deleted the report despite a Drive failure, the cascade would lose the row, and the sweep would only delete the file after the grace period if it were still listed. Do not rely on this, and prefer "report stays".
   - The delete should be `DELETE ... WHERE id = :id AND created_at < cutoff`, in the same locked tx as the final check. This avoids deleting a report that gained an attachment row in between. That cannot happen after 365 days, but the check is cheap.

7. **Batching and dry run.**
   - Use `LIMIT` batches (for example 100 reports). In dry-run mode, use `SELECT count(*)` aggregates and no locks. Keep a loop-progress rule so a persistent Drive failure does not spin on the same rows: select only rows not yet attempted in this run (keep a seen-id set in memory), or stop after N consecutive all-failed batches.
   - Mirror `usage-events-purge` (`cli.py:818-857`): `_cli_cleanup_scope` (commits per batch, not `_cli_session_scope`), fixed error messages, and never `str(exc)`.
   - Each batch should write a counts-only audit row (`attachments_purged` and `reports_purged` style, like `usage_events.purged`). Per R4, the audit row goes in the same transaction as the DB change.
   - The Drive delete is outside any transaction. Write the audit row after the DB mark, with counts only: no file ids, no attachment ids, no emails, no report content.

8. **Drive-failure semantics.** For a failed file, count it and leave the row (`file_deleted_at` NULL), so the next run retries (ticket AC). `DriveError` carries a code. Log or count codes only, never ids.

## Recommendations

- No migration, so the tier stays Medium unless the CLI or `deploy.md` paths are matched by High rules. Check `.github/risk-tiers.yml`. Note that audit action constants live in `app/modules/audit/actions.py` and may be touched.
- Add repository methods to `BugReportAttachmentRepository`/`BugReportRepository` (R1). The CLI service and the Drive store go in a service module, and ADM-030b's `SweepRecorder` must not be widened (A3).
- Order rules: Drive delete before DB mark/delete. Lock the report with `FOR NO KEY UPDATE SKIP LOCKED` and re-check the predicate. Hold the lock only across that report's few Drive calls.
- Tests (real Postgres, fake Drive): backdated `handled_at` at 89/91 days; reopened (status open, `handled_at` NULL) is kept; a concurrent reopen holding the lock makes the report skipped (open a second session with `FOR NO KEY UPDATE`); a Drive failure leaves the row unmarked and counted, and a second run completes; 365-day delete cascades attachments; a report with a failing file is not deleted; dry run changes nothing; no ids in stdout or `caplog`.
- `docs/deploy.md`: schedule it after the sweep, or run the purge first. They cannot conflict, but the sweep's grace period treats a purged-marked row as unreferenced, which is correct. Document the runner needs both Postgres and Google reachable (ADM-030b A4).

## Risks

- A reopen between the Drive delete and the DB mark loses images the ticket says must be kept. Mitigate with the lock held across the Drive delete (see 5). A residual risk is a long Drive stall holding the lock, which blocks a staff reopen on that one report. Use `lock_timeout` on the staff side or bounded Drive timeouts.
- If ADM-030b's sweep is not yet merged, ADM-031 depends on its contract (A3). If the order were reversed (DB first), a Drive failure would leak files until the sweep deleted them.
- Seq scans on `bug_reports` are fine now. Revisit if the table grows well beyond ~100k rows.
- A report deleted at 365 days before its files are gone leaves orphans (the sweep catches them only after the 24 h floor). Keep the "report stays if a file fails" rule.

## Open questions

1. Should a reopen after the Drive delete but before the mark be accepted as unavoidable (the report keeps no images) or prevented with the lock-across-Drive design? Default: lock across the report's Drive calls, with `lock_timeout`.
2. Is "reopened report keeps them until done again" measured from the new `handled_at` (the 90 days restart)? The CHECK and the update code make that the natural reading: reopen sets `handled_at=NULL`, and the next done sets a fresh `func.now()`. Confirm.
3. Batch size and per-run cap (default proposal: 100 reports per batch; a max-per-run cap like the sweep's `--max-deletes`, or none)?
4. Does a report older than 365 days that is still open count? The ticket says 365 days after creation regardless of state. Assume yes, and delete it.

Files read: `D:\Projects\SAF\spaceM\projects\org-admin-api\work\tickets\ADM-031\ticket.md`, the ADM-030b plan, the `bug_reports` module (`models.py`, `repository.py`, `service.py`, `staff_service.py`), `migrations/versions/20261120_d7a3f5b2e801_adm030_bug_report_attachments.py`, `app/cli.py:818-857`, `app/modules/attachments/drive.py:533-539`, and `app/core/config.py:89`.
