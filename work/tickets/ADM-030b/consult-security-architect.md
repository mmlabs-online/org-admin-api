# Security consult: ADM-030b (enable `attachments-sweep --apply`)

Read-only: nothing was run. Severity is for a permanent-delete command with no Drive trash recovery (ADR-0018 §8, spec l.513).
- **Sound:** the current rails. These are dry-run default, marker, grace floor, cap before the first delete, and listing before the reference check.
- **Blocking for PLAN:** F1, F2, F3 and F4.

## Findings

**F1 - High. Strict pair matching can delete a file that a live row uses.**
- The scope says to match `(attachment_id, drive_file_id)` pairs. Read literally, a Drive file whose `drive_file_id` is on a live row but whose `appProperties.attachment_id` differs from the row id counts as unreferenced and is deleted.
- `drive_file_id` is globally UNIQUE (`app/modules/bug_reports/models.py:138`), so the file id alone is the true reference key.
- AC2 (same attachment id, different file id) already holds when matching on file id only.
- Rule: a file is kept if **any** row with `file_deleted_at IS NULL` has its `drive_file_id`.
- A pair mismatch on a live row is an anomaly. Keep the file and count it; never delete it.

**F2 - High. Wrong or restored database: no rail today, only the cap of 100.**
- A migrated but empty or unrelated DB makes every file older than 48 h a candidate. A young deployment has fewer than 100 files, so `--max-deletes` does not help.
- The Drive marker has no environment id (`SERVICE_MARKER`, `drive.py:33,502-508`), and `APP_ENV` is not checked by the sweep. A local, staging or restore-drill process holding the `GOOGLE_DRIVE_*` keys can wipe production files.
- An unmigrated DB is safe: the missing table raises, which gives `reference_check_failed` (`sweep.py:84-87`).
- Spec l.215 says a restore leaves "files with no row - handled by the sweep". With `--apply` enabled, that means real screenshots uploaded after the dump get **permanently deleted**, and a later restore from a newer dump can no longer recover them.

**F3 - Medium. Audit (R4): no audit today, and Drive plus DB cannot be atomic.**
- `_attachments_sweep` (`cli.py:867-949`) opens no DB session.
- An audit row written only after the deletes is lost if the DB fails mid-run, leaving unaudited permanent deletes.
- Precedent: `SYSTEM_CLI` plus a counts-only `changes` object (`audit/purge.py:112-121`, `usage/retention.py:98-106`).
- `action` is format-checked only (`audit/models.py:34`), so a new action needs **no migration**.

**F4 - Medium. `old` is keyed by `attachment_id` (`sweep.py:70,79`).**
- Duplicates overwrite each other, so the order of the Drive listing decides which file is judged.
- Changing only the checker signature without re-keying by `file_id` could leave the wrong file as candidate. Re-key and change the Protocol together.

**F5 - Low/Medium. A partial run loses its evidence.**
- Only `DriveError` is caught in the delete loop (`sweep.py:96-100`). Any other exception, or Ctrl-C, discards `SweepResult`: the CLI prints `MSG_SWEEP_UNEXPECTED` with no list and no count (`cli.py:943-946`).
- `delete()` treats 404 as success (`drive.py:533-539`), so `deleted` means "gone", not "deleted by us".

**F6 - Upload race: no exploitable race, if the order is kept.**
- `attachment_id` is fresh per upload, and the row is inserted only in the request that created the file (`service.py:290-295`, `_record` 341-368). Drive create is bounded to 60 s. Tx 2 has no `lock_timeout`, but 24 h far exceeds any request life.
- A file older than the grace period can therefore never legitimately gain a row later.
- The order must stay **list, then check, then delete**. Checking before listing would break it.
- The grace period compares Google's `createdTime` with the **local host clock** (`cli.py:905`). A VM clock running ahead erodes the floor. `audit/purge.py:38-45` uses the DB clock.
- `_parse_time` falls back to "now" (kept), which is safe.

**F7 - Low. DB session lifetime.**
- `_cli_session_scope` (`cli.py:238-251`) wraps everything in one transaction. Around the whole run it would stay idle-in-transaction for up to 45 s per delete.
- It is also writable and commits on exit. A dry run should be unable to write.

**F8 - Low. Output hygiene.**
- `app_key` is printed raw from Drive (`drive.py:557-562`, `cli.py:921-924`). ADM-027 💭4 is still open: control characters can reach the terminal.
- With AC2, the output can say `deleted attachment <id>` for an id that is a **live row**. An operator would read that as a lost attachment.
- `StoredFile` and the new reference or pair types carry the file id in their default dataclass `repr` (`store.py:28-34`).
- The new bind values are Drive ids. They are covered by `hide_parameters=True`, the `db_echo` refusal (`cli.py:232`) and `from None`.

**F9 - Info. Existing tests pin the old Protocol.**
- `Checker.referenced(attachment_ids)` is in `tests/test_attachments_sweep.py:20-28` and `tests/test_cli_attachments.py:34-39`. Many tests run `--apply` with `Checker(set())`, so they need updating for R2.
- `fake_drive.add_file` gives a random `report_id` unless one is passed (`tests/fake_drive.py:99`). Tests must seed matching reports.

## Recommendations

**R1 (AC1-AC3; F1, F4). Match on file id, fail towards keeping.**
- Key candidates by `file_id`.
- Checker: `async def check(files: Collection[StoredFile]) -> ReferenceResult`. A live row (`file_deleted_at IS NULL`) with that `drive_file_id` means kept.
- If that row's `id` differs from the file's `attachment_id`, keep the file and increment `mismatched`.
- A row with `file_deleted_at` set does not protect its file.
- Chunk the query (for example 1000 ids; asyncpg has a bind limit of about 32k). Any failed chunk aborts the whole run before the first delete.
- Record in the plan that this reads the ticket's "pairs" wording as file-id match plus mismatch-kept.

**R2 (AC1, AC3; F2). Two database-identity guards, checked after the reference check and before any delete.**
- **(a) Report witness.** `StoredFile.report_id` is already available. An upload orphan's report was committed *before* the Drive create (tx 1), so in the right DB it exists.
  - A candidate whose `report_id` is missing or not in `bug_reports` is **not deleted**. It is counted as `unknown report`.
  - If any exist, dry run prints the count.
  - `--apply` refuses with `unknown_reports`, nothing deleted (proposed default). One unknown report is strong evidence of a wrong or older DB.
  - No code path in `app/` deletes `bug_reports` rows today, so false positives should be nil. ADM-031 must delete Drive files before the report rows, or it will trip this guard.
- **(b) Overlap.** Refuse `--apply` with `no_overlap` when there are candidates but **no** listed aged file matches any DB row (live or marked deleted). This covers the empty DB even if (a) is later relaxed. The cost is that a store holding only orphans cannot be swept; acceptable.
- Add fixed messages, and replace `.get(reason, MSG_SWEEP_TOO_MANY)` (`cli.py:911-914`) with an explicit map, because the fallback would mislabel new reasons.
- Do not add `--force` or any bypass flag in this ticket.

**R3 (spec l.215; F2). Restore runbook in `docs/deploy.md`, "Sweep of untracked files" (l.1116).**
- Guard (a) does not catch a file uploaded after the dump to a report that is *in* the dump. No code can distinguish it from an orphan.
- Rule: after any restore, never run `--apply` with a grace period that reaches past the dump time. Use `--grace-hours` at or above (hours since the dump) + 24, until the owner accepts losing the post-dump files. Files older than the dump are judged correctly.
- Never put production `GOOGLE_DRIVE_*` values or the production root id in a non-production or restore-drill environment; each environment gets its own root folder.
- Always do a dry run and compare counts first.
- Amend ADR-0018 §8 with R1, R2, R4 and this rule.

**R4 (CLAUDE.md R4; F3, F5). Write-ahead audit, two rows, `SYSTEM_CLI`, `AuditContext.NONE`.**
- `attachment_sweep.started`: committed **before** the first delete. If that commit fails, nothing is deleted.
  - Changes: `run_id`, `grace_hours`, `max_deletes`, `candidates`, `attachment_ids` (our UUIDs; needed, because deletion is irreversible and the CLI's stdout is not retained).
  - `--max-deletes` allows 10000, so write the ids in chunked rows of 500 or fewer per row, all committed up front.
- `attachment_sweep.finished`: `run_id`, `deleted`, `error_code` (or `unexpected`). Write it in `finally`, also on partial failure. If this write fails, exit 1 with a fixed message that the started rows stand.
- No rows on dry run or zero candidates.
- Key names must avoid `hash|token|password|cookie|email|secret` (`audit/service.py:28`). Never include Drive ids.
- Cheaper alternative: counts only, like the purge precedents. I advise against it because the deletes are permanent and not tied to a predicate that can be reproduced later.

**R5 (F5). Keep the delete loop's evidence.**
- Catch `DriveError`, then any `Exception`. Both stop the loop, keep the partial `SweepResult`, and exit 1.
- Print per-item lines and the count for what was actually deleted, also on error.

**R6 (F6, F7). Session and clock.**
- Reference check in its own short session: `SET TRANSACTION READ ONLY` as the first statement, plus a `statement_timeout`. Close it before any delete.
- Audit rows use separate short transactions.
- Open the scope lazily, so `store not configured` and usage errors never touch the DB.
- Take `now` as `min(db_now, host_now)`. It is cheap and protects the 24 h floor.
- Keep list, check, delete in that order, with a comment and a test.

**R7 (R1, R8). Wiring.**
- Put the DB checker in `bug_reports/` (repository layer). `attachments/sweep.py` keeps only the Protocol, with no ORM import.
- `amain` builds the checker when none is injected.
- Keep the service-level `no_reference_checker` refusal. Remove the CLI's "references not checked" mode: a dry run without a DB must fail, not list referenced files as deletable (F8 misread).
- The rotation check at `deploy.md:1102` then also needs the DB. The `migrate` service is the documented way to run it (`deploy.md:1138`), so state it there. Update `cli.py:164-171` and the module docstring.

**R8 (AC4; F8). Output hygiene.**
- Validate `app_key` against `_APP_KEY_RE` in `list_files`, otherwise `None`.
- Label AC2 items `duplicate of a tracked attachment`.
- `field(repr=False)` on `file_id` in `StoredFile` and any new type.
- Checker errors stay `from None`; never `logger.exception`.

**R9. Tests to require**
- Checker with a real DB: live pair kept; same attachment id with a different file id deleted **and the live file survives**, in both listing orders; file id match with a different attachment id kept; `file_deleted_at` row means deleted.
- Two Drive files with one attachment id and no row: both listed.
- Checker failing on the second chunk: 0 deletes, no DSN or SQL in the output.
- Empty migrated DB: refused, 0 deletes. Unknown report: refused, 0 deletes. Missing `bug_report_attachments` table: refused.
- Audit commit failure before deletes: 0 deletes. Drive failure on delete 2: `finished` row says 1. Non-Drive exception mid-loop: partial count printed and audited. Dry run: no DB write.
- Order test: a row committed between the listing and the check keeps its file.
- Boundaries: exactly at grace; exactly `--max-deletes`.
- `_assert_no_ids` over stdout, stderr, `caplog` at DEBUG, **and** the audit rows' JSON.

## Risks
- **Residual after R2:** post-dump files on reports that are in the dump (runbook only, R3), and a DB that is a stale full clone of production. An environment id in `appProperties` would not solve either, and existing files lack it.
- **ADM-031 coupling:** if it deletes report rows before the Drive files, guard (a) blocks the sweep. Note it in the ADM-031 handoff.
- **Pre-existing, outside the diff (follow-up):** `_record` treats any failure of `repo.commit()` as "not committed" and discards the Drive file (`service.py:368-372`). A commit that succeeded with its acknowledgement lost leaves a live row with a deleted file. Safer: do not discard on an ambiguous commit, and let the sweep collect it now that it works.
- **Two concurrent `--apply` runs:** harmless (404 is success), but both audit the same ids. An advisory lock is optional.
- **No schedule:** keep the sweep a manual command in this ticket. An unattended `--apply` removes the human dry-run check.

## Open questions (for Ming, at the plan gate)
1. On unknown-report candidates, should `--apply` refuse the whole run or skip those files? **Default: refuse.** Alternative: skip and count.
2. Is per-file attachment-id audit (R4) acceptable, or counts only? **Default: ids in chunked rows.**
3. Does any non-production environment or restore drill use the production Drive root? **Default: assume possible, so R2 is required.** If it exists, give it its own root before `--apply` is used.
4. Should `--apply` require an interactive confirmation (retype the candidate count)? **Default: no**; it runs through the `migrate` service, and the dry run plus R2 and the cap suffice.
5. File-id match with mismatch-kept (R1) instead of literal pair matching? **Default: yes**; AC2 is still met.
