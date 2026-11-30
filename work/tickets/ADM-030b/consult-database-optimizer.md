**Findings**

1. The current `ReferenceChecker` protocol cannot meet the ticket (`app/modules/attachments/sweep.py:20-21`). It is `referenced(attachment_ids) -> set[UUID]`, which matches by attachment id alone. Scope bullet 1 and AC2 require `(attachment_id, drive_file_id)` pairs, so the protocol has to change. The only callers are `sweep.py:85`, `cli.py:278` and `cli.py:872`, plus `tests/test_attachments_sweep.py` (fake checkers).

2. `SweepService.run` keys candidates by attachment id (`sweep.py:70,79`). Two Drive files that carry the same `attachment_id` appProperty collide, and the later one overwrites the earlier. That is exactly the AC2 case: an orphan sharing an id with a referenced file. Also, `kept` is applied with `old.pop(attachment_id)` (`sweep.py:88-89`), so it would drop both files. Key the candidates by `file_id` (a list, or a dict keyed by file_id) and have the checker return the referenced pairs.

3. The schema already supports the lookup (`app/modules/bug_reports/models.py:124-156`, migration `20261120_d7a3f5b2e801`):
   - `drive_file_id` has a UNIQUE constraint, so it has a unique btree index. `id` is the primary key. A lookup by `drive_file_id` is therefore an index lookup and needs no new migration or index. This keeps the ticket off the High path of migrations.
   - Upload writes `BugReportAttachment(id=attachment_id, drive_file_id=file_id)` (`service.py:349-356`). The Drive appProperty `attachment_id` is the same uuid4 (`drive.py:498-506`, `service.py:290-291`).

4. Suggested query shape: one statement per batch.
   ```sql
   SELECT drive_file_id FROM bug_report_attachments
   WHERE drive_file_id = ANY(:file_ids) AND file_deleted_at IS NULL
   ```
   - The `drive_file_id = ANY(:ids)` form uses `uq_..._drive_file_id`.
   - Filtering on `file_deleted_at IS NULL` implements scope bullet 3 (a deleted-file row counts as unreferenced).
   - `id` is not needed for correctness, because `drive_file_id` is unique. To satisfy "match pairs", also require `id = attachment_id`. The ORM equivalent is `tuple_(id, drive_file_id).in_(pairs)`, or `(id, drive_file_id) IN (VALUES ...)`. Both can use the unique index or the PK. Return the set of `(UUID, str)` pairs that matched. Select only those two columns, with no `SELECT *`.
   - Whether to filter by `file_deleted_at IS NULL` in SQL or in Python is a style choice. SQL is simpler.

5. Batching:
   - `max_deletes` caps deletions, not the candidate count. `len(old)` can be large, for example after a long Drive backlog.
   - asyncpg limits a statement to 32767 bind parameters. `ANY(:ids)` with an array parameter is a single bind and is safe, but a `tuple_ IN` list is not.
   - Recommend chunks of about 500 pairs, in one read-only session, with the whole check completing before any delete. Any exception in any chunk maps to `reference_check_failed`, which `sweep.py:84-87` already does with nothing deleted (AC3).
   - The existing `except Exception` at `sweep.py:86` also hides the DB error text. Keep it, since the CLI must not print Drive ids or DB parameters (AC4).

6. Isolation and races with uploads:
   - Upload order is: Drive create (file `createdTime` is set), then tx 2 inserts the row and commits (`service.py:290-296,349-368`). A file can legitimately exist with no row, for up to `STORE_DEADLINE_SECONDS` plus the tx-2 time.
   - The 24 h grace floor (`sweep.py:15`, enforced at `sweep.py:58`) is far larger than that window, so the sweep never lists a file whose row is still being written.
   - Read committed (the default) is sufficient. Do not use SERIALIZABLE or `FOR SHARE`. Locks would add risk for no gain.
   - The residual race is only a row inserted after the check and before the delete, for a file already more than 24 h old. That cannot happen, because `_record` runs right after the create. A delete failure also does not leave a dangling row. `_discard` removes the file only on failure.
   - Keep the grace comparison based on Drive's `createdTime` (`drive.py:565`), not the DB clock.
   - Make the checker open its own short session (via the session factory), not a request-scoped one. Close it before the deletes start, so no connection is held during Drive calls.

7. Wiring (`cli.py:867-908`): `checker` is injected for tests but is `None` in production, so `--apply` is refused (`sweep.py:66-67`). When `checker is None` in `_attachments_sweep`, build the DB checker from `settings`. Pass `reference_check_failed` through unchanged. A DB connection failure while constructing the checker should also surface as the same `MSG_SWEEP_CHECK_FAILED` refusal, not a traceback. Any print line today uses only `attachment_id`, never `file_id` (`cli.py:921-928`), which is fine for AC4. Do not add file ids to the checker's log or error strings.

8. Dry-run: should the dry run also use the DB checker? Yes. `references_checked` is already tracked, and a dry run that lists referenced files as deletable is misleading. If the DB is unreachable during a dry run, `reference_check_failed` is still the right outcome (fail closed).

**Recommendations** (each tied to a criterion)
- AC2: change the protocol to `referenced(pairs: Collection[tuple[UUID, str]]) -> set[tuple[UUID, str]]`. Re-key `SweepService.old` by `file_id` (or hold a list of `(file_id, SweepItem)`).
- AC2 tests: add a case where the DB has attachment id A with file F1 and Drive has file F2 carrying id A. F2 must be a candidate. Add a second case where F1 and F2 both carry id A: F1 is kept and F2 is deleted. This covers the dict-collision bug in finding 2.
- Scope bullet 3 test: a row with `file_deleted_at` set makes its file a candidate.
- AC3: a checker that raises in the 2nd chunk deletes nothing. Test with the fake Drive and a multi-chunk batch.
- AC1: the grace and `max_deletes` behavior is already covered. Add DB-backed tests in `tests/` that use the real test Postgres plus the fake Drive.
- AC4: assert in the tests that stdout, stderr and caplog contain no file id.
- No migration and no new index. The change stays in `app/modules/attachments/` and `app/cli.py`. The checker could live in `app/modules/attachments/` or `app/modules/bug_reports/repository.py`. Per R1, put the SQL in a repository class, and give the sweep module a thin adapter. Keep the attachments module free of a hard import of bug_reports if the module layering matters.

**Risks**
- Silent wrong-delete risk if the dict collision (finding 2) is not fixed. A pair-matching checker alone would not prevent it.
- Parameter-limit failure for large Drive listings if per-id binds are used. Use array binds or chunking.
- The checker returning pairs for rows with `file_deleted_at` set would protect the file and so defeat bullet 3. Filter in the query.
- A High-tier PR is not expected unless paths under `app/core/` or migrations are touched. The ticket carries a plan-approval gate anyway.

**Open questions**
1. Should "referenced" ignore a row whose report is closed or purged? Proposed default: no. Only `file_deleted_at` matters, and ADM-031 owns purge.
2. Chunk size 500: acceptable default?
3. Should the checker live in `bug_reports` (repository) or `attachments` (adapter)? Proposed default: SQL in a `bug_reports` repository method, and a thin adapter class in `attachments/sweep.py`'s caller (CLI).
