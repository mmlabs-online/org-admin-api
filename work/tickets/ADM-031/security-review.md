# Security review — ADM-031

Saved by the orchestrator (the appsec agent is read-only at REVIEW).

## Attempt 1 (appsec-engineer, 2026-11-30)

**Verdict: PASS.** No blockers and nothing that must be fixed. Two should-fix items and a few notes.

Targeted tests pass against `org_admin_test_impl` (`tests/test_bug_reports_retention.py`, `tests/test_cli_bug_reports_purge.py`, `tests/test_attachments_sweep*.py`): 58 passed. The full `make check` was left to the reviewer.

### Deletion safety (verified)
- **Dry run is the default and writes nothing.**
  - `app/cli.py` (`_bug_reports_purge`): `--apply` is `store_true`, and the Drive store is built only when `apply` is set.
  - `app/modules/bug_reports/retention.py:178-186`: the dry run is `SET TRANSACTION READ ONLY` as the first statement, counts only, never touches `store` and never commits.
- **Selection is correct.**
  - `retention.py:56-61` uses strict `<` on `handled_at` (90 days) or `created_at` (365 days), and only for live rows (`file_deleted_at IS NULL`).
  - Both cutoffs come from the DB clock (`retention.py:75-90`), with floors that cannot go below 90/365 days and a type check.
  - "Done" means `handled_at` is set, enforced by the `handled_iff_done` CHECK in `models.py:45`. Reopen clears `handled_at` (`staff_service.py:157`), so reopened reports drop out of the selection. Re-done reports get `handled_at = now()`, so their 90-day clock restarts.
- **Reopen race is closed.**
  - `lock_due` (`retention.py:115-125`) re-checks the predicate under `FOR NO KEY UPDATE OF bug_reports SKIP LOCKED`, the same lock strength as staff `get_for_update` (`repository.py:343-348`).
  - The lock is held across the Drive call (`retention.py:246-252`), so a PATCH that reopens the report waits instead of losing its files.
- **Order is Drive first, then mark.**
  - The row is marked and the audit row written only after `store.delete` returns (`retention.py:250-266`).
  - On a DriveError or timeout the transaction rolls back and the row stays live (`retention.py:225-226`). The next run gets a 404, which `drive.py:538` treats as success.
  - A crash between the Drive delete and the commit heals itself the same way; `test_audit_failure_after_drive_delete_self_heals` covers this.
- **A report is deleted only when no live file is left** (`retention.py:142-157`). The batch CTE is `MATERIALIZED` with `FOR UPDATE SKIP LOCKED` (BUG-001 rescan case). `ON DELETE CASCADE` exists only on `bug_report_attachments.report_id` (`models.py:142-148`), and no other FK points at `bug_reports`, so the delete cannot fail on a RESTRICT.
- **No overlap with uploads.** Uploads are refused unless the report is open and inside the upload window (`service.py:257-260`). If a report disappears before `_record`, `lock_report` returns None and the upload is discarded. Neither rule can match a report that can still take uploads.

### Interaction with the attachment sweep (verified)
Purged files are gone from Drive before their rows are marked. If the sweep runs at the same time, the worst case is a second delete that gets a harmless 404. Reports are deleted only after all their files are marked, so the cascade never leaves a live Drive file without a row. `test_sweep_after_full_purge_has_nothing_to_do` covers the ADM-030b Q2 guard.

### Output, logs, audit (verified)
- Stdout carries counts, cutoffs and Drive error code names only.
- Every unexpected exception prints the fixed `MSG_BUG_REPORTS_PURGE_FAILED` line, never `str(exc)`.
- The engine runs with `hide_parameters=True, echo=False` (`cli.py:278-280`).
- Audit rows use `SYSTEM_CLI` and `AuditContext.NONE`, no target. `changes` holds only cutoffs and counts (`retention.py:256-265, 276-285`), each row in the same transaction as its change (R4).
- Drive log lines contain op, code, status and attempt only (`drive.py:119`, `drive.py:175`).

### 🟡 Should fix
1. **A file skipped because of a lock does not affect the exit code** (`retention.py:51-53`, `243-245`, `222-223`).
   - `files_skipped` mixes "no longer due" (correct) with "report locked by another session", and `incomplete` ignores `files_skipped` and `reports_kept`. If a staff edit holds a report during the run, its files are skipped and the run exits 0 with "skipped N"; scheduled monitoring never sees that a past-retention screenshot survived. The next run usually picks it up, so not a blocker.
   - Fix: have `lock_due` tell the two cases apart (e.g. a plain `SELECT` when the locking `SELECT` returns None) and count locked files as `pending`; or document in `docs/deploy.md` that `skipped > 0` / `kept > 0` with exit 0 means "run again".
2. **One audit row per deleted file** (`retention.py:256-265`).
   - The ticket asks for "audited like the existing purges", which write one summary row per batch. The first production `--apply` could write thousands of `bug_report_attachments.purged` rows with `deleted: 1`, flooding the audit log and the admin audit view.
   - Per-file rows keep the audit atomic with each mark (R4): a design trade-off, not a bug.
   - Fix (here or a follow-up): keep the per-file mark and commit, but write the audit row with every N-th mark (e.g. every 100, or at phase end) with `deleted: n`; or record per-file rows as an accepted decision in `work/decisions.md`.

### 💭 Notes
- `retention.py:241, 251`: a staff PATCH on a report being purged can wait up to about 15 s (Drive timeout with retries). Acceptable for a weekly job; the runbook could suggest an off-hours run.
- `retention.py:183-186`: the dry-run `would delete` count for reports includes reports whose files could fail in Drive; it is an upper bound. Worth one sentence in `deploy.md`.
- `retention.py:188`: `ValueError("a store is required to apply")` has a fixed message and is caught by the generic handler; nothing leaks.
- Two concurrent purges are safe: `SKIP LOCKED`, the fresh predicate check after commit, and the `file_deleted_at IS NULL` guard in `mark_deleted` (`retention.py:131-134`) prevent double marking or double audit rows.

### Follow-ups (out of scope)
- Plan Q2 (b)/(c): an "already absent" count and a DB/host clock-skew guard — ADM-031b before the first production `--apply`, if Ming takes them.
- Plan Q3: orphan screenshots in a store with no new uploads can outlive retention until the ADM-030b guard is relaxed (belongs with ADM-030b's Q2).
