Status: BLOCKED

# Plan — ADM-030b: Bug reports: wire the attachment sweep to the attachment table

**Why BLOCKED:** three scope decisions need Ming (`## Blocking questions`). The plan below is complete and assumes
the defaults. "Theo mặc định" is enough to make it READY. The parts that go beyond the ticket text are tagged
**[Q2]** and **[Q3]**; if Ming declines one, the implementer drops every row and step carrying that tag and nothing
else changes.

## Scope summary
- `docs/spec-v1.md` §5.12, l.208: "The DB row is written after Drive accepts the file; if the DB write fails the Drive
  file is deleted; Drive creates are never retried. A sweep CLI (dry-run by default) deletes untracked Drive files
  older than a grace period."
- ADR-0018 §8: "`--apply` deletes permanently, only files with our marker, older than the grace period (default 48 h,
  floor 24 h), that no attachment row references, at most `--max-deletes`. It fails closed: no reference checker, a
  failing checker or too many candidates delete nothing."
- ADR-0018 §9: "The CLI prints our attachment ids and app keys, never Drive ids".
- ADR-0023, Consequences: "Slice 2 (ADM-030b) wires the sweep to these rows. ADM-031 sets `file_deleted_at` and deletes
  the Drive files on retention purge."
- ADM-027 `security-review.md` 💭 3: "The sweep matches references by `attachment_id` only, and duplicate ids overwrite
  each other ... a second Drive file with the same `attachment_id` is never considered."
- Batch 2026-11-20-1 Q8: "sweep wiring (DB ReferenceChecker matching (attachment_id, file_id)) moves to a new follow-up
  ticket ADM-030b; `--apply` stays refused until then."
- `work/decisions.md`: nothing on the sweep.

## Acceptance criteria → verification
| # | Criterion (ticket.md) | How the reviewer verifies it |
|---|---|---|
| 1 | "Dry run lists only unreferenced files older than the grace period; `--apply` deletes exactly those (fake Drive tests)." | T1, T2, T7, T8, plus the existing sweep tests after the Protocol update |
| 2 | "A Drive file whose attachment id exists but with a different file id is treated as unreferenced." | T3 (both listing orders, live file survives), T4 |
| 3 | "A reference-check failure aborts with nothing deleted." | T9, T10, T11 |
| 4 | "No Drive ids in CLI output or logs." | T12 (stdout, stderr, `caplog` at DEBUG); with [Q3] also the audit rows' JSON (T16) |
| 5 | Scope bullet 3: "Rows with `file_deleted_at` set count as unreferenced for their Drive file." | T5 |
| 6 | Scope bullet 2: "keep dry-run default, the 24 h grace floor, `--max-deletes` and the owner marker." | Existing `test_grace_floor`, `test_max_deletes_aborts_before_deleting`, `test_sweep_grace_floor_and_usage`, `test_list_files_pages_and_filters` stay green. No change to `drive.py` |
| 7 | R8 | `make check` green; `uv run alembic check` clean (no model change) |

## Ming verification after merge
- After M-1 (Drive keys in production) and a deploy: dry run in production, check that the listed count is plausible,
  then run `--apply`. **Where to run it needs a check.** `docs/deploy.md` l.1138 says the `migrate` service, but l.388
  says that service is "only on the `db` network", which l.40 calls internal. It may have no route to Google. The sweep
  needs both Google and Postgres (see A4).

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/modules/attachments/sweep.py` | New Protocol, re-key candidates by file id, mismatch handling; [Q2] overlap guard; [Q3] recorder hook | AC1-AC3 | no |
| `app/modules/bug_reports/repository.py` (class at l.80-153) | `BugReportAttachmentRepository.live_files(file_ids)` | AC1-AC3, R1 (SQL in a repository) | no |
| `app/modules/bug_reports/attachment_sweep.py` (new) | `DbReferenceChecker`; [Q3] `AuditSweepRecorder` | Adapter; keeps `attachments/` free of ORM imports | no |
| `app/cli.py` (l.21-26, 164-171, 281-288, 867-949) | Pass `session_scope`, build the checker, explicit refusal map, messages, docstring | Scope bullet 2 | no |
| `app/modules/audit/actions.py` (l.80-95) | [Q3] two actions | R4 | no |
| `tests/test_attachments_sweep.py`, `tests/test_cli_attachments.py` | Update the fake checkers to the new Protocol; replace the two "no checker" CLI expectations | Protocol change | no |
| `tests/test_attachments_sweep_db.py` (new) | DB-backed tests | AC1-AC5 | no |
| `docs/deploy.md` (l.1102-1103, 1116-1138) | Sweep section: new behaviour, where to run, restore rule, duplicates note | Operator runbook; current text is wrong after this ticket | no |
| `docs/adr/0018-attachment-storage-google-drive.md` (§8) | Amend with the matching rule, [Q2], [Q3] | Decision outlives the ticket | no |

Predicted tier: **Medium** (no path matches `.github/risk-tiers.yml` `high:`). Estimate: about 170 product and 220 test
lines with all defaults; about 90 and 150 without [Q2] and [Q3].

## Data model / migration
None. `uq` on `bug_report_attachments.drive_file_id` (`models.py:138`) already indexes the lookup. [Q3] needs no
migration: `audit_log.action` is format-checked only and `changes` is JSON.

## API contract
None. CLI only; flags, exit codes (0/1/64) and existing output lines are unchanged, except:
- `note: references not checked ...` disappears, because references are always checked. A dry run without a reachable DB
  now exits 1 with `MSG_SWEEP_CHECK_FAILED`.
- New line, only when the count is above 0: `note: <n> files kept: their attachment id does not match the row` (Q1).
- New fixed error lines for [Q2] and [Q3].

## Tests to write
`T` = `tests/test_attachments_sweep_db.py` (real test Postgres through `db_session`, `FakeDrive`, scope injected with
`session_scope`, as in `tests/test_cli_audit_purge.py:31-43`) unless noted. Build report rows as in
`tests/test_bug_report_attachments_migration.py:48-65`.

| # | Test (file › name) | Covers |
|---|---|---|
| T1 | T › `test_dry_run_lists_only_old_unreferenced` (live row, orphan, young file) | AC1 |
| T2 | T › `test_apply_deletes_exactly_the_candidates` | AC1 |
| T3 | T › `test_same_attachment_id_other_file_id_is_deleted_live_file_kept` (parametrized over both listing orders) | AC2, dict collision |
| T4 | T › `test_two_files_one_attachment_id_no_row_both_listed` | AC2 |
| T5 | T › `test_file_deleted_at_row_does_not_protect_its_file` | Scope bullet 3 |
| T6 | T › `test_live_file_id_with_other_attachment_id_is_kept_and_counted` | Q1 |
| T7 | T › `test_row_committed_after_listing_keeps_its_file` (fake store inserts the row when the listing ends) | list, check, delete order |
| T8 | `test_attachments_sweep.py` › `test_boundaries`: age exactly the grace is a candidate, 1 s younger is not; exactly `max_deletes` candidates are deleted | AC1 rails |
| T9 | T › `test_checker_failing_on_second_chunk_deletes_nothing` (chunk size patched to 1) | AC3 |
| T10 | `test_cli_attachments.py` › `test_sweep_db_unreachable_refuses` (dry run and `--apply`; a scope raising `OperationalError` with a DSN in it): exit 1, `MSG_SWEEP_CHECK_FAILED`, no DSN or SQL in output, 0 deletes. Replaces `test_sweep_apply_refuses_without_reference_checker`; the service-level `test_apply_refuses_without_checker` stays | AC3, AC4 |
| T11 | `test_cli_attachments.py` › `test_sweep_usage_and_not_configured_never_open_the_db` (scope that raises `AssertionError`) | lazy scope |
| T12 | `test_cli_attachments.py` › extend `test_sweep_output_has_no_drive_ids` to the DB checker and `caplog` at DEBUG | AC4 |
| T13 | [Q2] T › `test_apply_refused_when_no_listed_file_matches_a_row` (empty table): exit 1, 0 deletes; the dry run still lists the candidates and prints the note | guard |
| T14 | [Q2] T › `test_overlap_with_one_live_file_allows_apply` | guard |
| T15 | [Q3] T › `test_started_row_failure_deletes_nothing` | audit |
| T16 | [Q3] T › `test_apply_writes_started_and_finished_rows` (counts, `SYSTEM_CLI`, no Drive id in `changes`) | audit, AC4 |
| T17 | [Q3] T › `test_drive_failure_on_second_delete_records_deleted_1` and `test_non_drive_exception_records_partial_count` | audit |
| T18 | [Q3] T › `test_dry_run_and_zero_candidates_write_no_audit_row` | audit |
| T19 | [Q3] T › `test_finished_row_failure_exits_1_after_printing_the_deleted_lines` | audit |

With [Q2], every existing `--apply` test needs one aged live file or a fake checker that returns one. Give the fake
`Checker` a live file by default instead of loosening the guard.

## Approach
1. **`sweep.py`: Protocol and pure decision.** Replace `referenced(attachment_ids)` with
   `async def live_files(self, file_ids: Collection[str]) -> Mapping[str, UUID]`: file id → attachment id, for rows with
   `file_deleted_at IS NULL`. Change `old` to `dict[str, SweepItem]` keyed by `file_id`. After listing, call the checker
   once on `list(old)`. For each returned file id that is in `old`, remove it from `old` (kept); if the row's id differs
   from the item's `attachment_id`, add 1 to `result.mismatched` (Q1). Keep `except Exception: raise
   SweepRefused("reference_check_failed") from None`, and the order **list → check → delete** with a comment saying why
   (a check before the listing would miss rows of files listed later). Keep the `no_reference_checker` refusal.
2. **[Q2] Overlap guard.** After the reference check, with candidates left and an empty checker result (no listed aged
   file matches a live row): on `--apply` raise `SweepRefused("no_overlap")`; on a dry run set `result.no_overlap` so
   the CLI prints a note. Order of checks: no_overlap, then too_many, then [Q3] started row, then deletes.
3. **[Q3] Recorder hook.** `class SweepRecorder(Protocol): async def started(self, candidates: int) -> None; async def
   finished(self, deleted: int, error: str | None) -> None`. `run()` awaits `started` right before the first delete,
   only when `apply` and there is at least one candidate. If it fails: `SweepRefused("audit_failed") from None`, nothing
   deleted. The delete loop runs in `try/finally`. `finished` gets the real `result.deleted` and the error code
   (`DriveErrorCode` value, `unexpected`, or None). If `finished` fails, set `result.audit_incomplete = True` and never
   mask the original exception.
4. **`BugReportAttachmentRepository.live_files`.** `select(drive_file_id, id).where(drive_file_id.in_(chunk),
   file_deleted_at.is_(None))`, two columns only, chunks of 500 (asyncpg bind limit 32767; module constant so T9 can
   patch it). No locks, default isolation.
5. **`bug_reports/attachment_sweep.py`.** `DbReferenceChecker(scope)` opens the scope inside `live_files`, runs the
   repository and closes it before returning, so no connection is held during Drive calls. [Q3]
   `AuditSweepRecorder(scope, grace_hours, max_deletes)`: each call is its own short transaction ending in
   `repo.commit()`; `AuditLogger.record(action, actor=SYSTEM_CLI, ctx=AuditContext.NONE, changes=...)`. Both actions
   carry the same `run_id` (uuid4).
   - `attachment_sweep.started`: `{run_id, grace_hours, max_deletes, candidates}`
   - `attachment_sweep.finished`: `{run_id, deleted, error_code}`
   - Counts only: no Drive ids, and no key matching `_FORBIDDEN_KEY` (`audit/service.py:28`).
6. **`cli.py`.** `amain` passes `session_scope` to `_attachments_sweep`. After the store is built, and only if `checker`
   is None: `scope = session_scope or (lambda: _cli_cleanup_scope(settings))`, `checker = DbReferenceChecker(scope)`.
   Do not use `_cli_session_scope`: it commits on exit. Replace `.get(reason, MSG_SWEEP_TOO_MANY)` with an explicit
   dict indexed by reason, so an unknown reason falls through to `MSG_SWEEP_UNEXPECTED` instead of being mislabelled.
   Remove `MSG_SWEEP_UNCHECKED` and reword `MSG_SWEEP_NO_CHECKER` without "ADM-030". With [Q3], print the per-item lines
   first, then the Drive and audit error lines (both when both apply), exit 1. Update the module docstring l.21-26.
7. **Docs.** `deploy.md`:
   - References are always checked and the command needs Postgres (also for the rotation check at l.1102).
   - A printed attachment id can also belong to a live row: the file is then a duplicate and the tracked image is safe.
   - Restore rule: after any DB restore, `--apply` only with `--grace-hours` at or above (hours since the dump) + 24,
     because files uploaded after the dump look like orphans and are deleted for good.
   - Never put production `GOOGLE_DRIVE_*` values in a non-production or restore-drill environment.
   - Dry run first, compare counts. Where to run: A4.

   ADR-0018 §8: amend in place with a dated note.
8. **Rules.** R1: SQL only in the repository; `attachments/sweep.py` imports no ORM. R2: no schema change. R4: [Q3].
   R5/R11: no ids, DSN or exception text in output; `hide_parameters=True` and the `DB_ECHO` refusal stay. R7: follow-ups
   below stay out of the diff.

## Specialist input used
| Item | Decision |
|---|---|
| DB 1, 2, 5, 7, 8; Security F4, R7, R1 (chunks) | Adopted: new Protocol, key by file id, chunk 500, DB checker also on the dry run, checker in `bug_reports` |
| DB 4 (literal pair in the WHERE) vs Security F1/R1 (file id, mismatch kept) | Security adopted as the default, **Q1**. Returning file id → attachment id makes either answer a one-line change in `run()` |
| DB 3, 6; Security F6 (order) | Adopted: no migration, read committed, list → check → delete |
| Security R2(b) overlap guard | [Q2], proposed yes |
| Security R2(a) report witness | **Rejected as default, Q2.** It deadlocks with ADM-031: an orphan has no row, so ADM-031 cannot delete its file, and once its report is purged at 365 days (or by ADM-049) its `report_id` is unknown. "Refuse" would then block every later `--apply`; "skip" would keep that file forever. The consult assumed nothing deletes reports; ADM-031 is the next ticket in this batch |
| Security R3 restore runbook | Adopted (docs only) |
| Security R4 audit | [Q3], counts only in two rows. Per-file id rows rejected as default: orphans have no row or prior audit entry, and size |
| Security R5 partial evidence | Partly: the [Q3] `finally` row keeps the count. Catch-all in the loop: follow-up |
| Security R6 clock `min(db, host)` and `statement_timeout` / `READ ONLY` | Rejected: the host clock would have to run about 23 h ahead to defeat the 24 h floor (an upload lives minutes); the check is one SELECT whose session never commits, and any DB error refuses. Follow-up |
| Security R8 `app_key` validation, `repr=False`, duplicate label | Follow-up (open ADM-027 💭 4 and hardening), not needed for an acceptance criterion; duplicates get a docs note |
| Security R9 tests | Adopted for the parts in scope |
| Security "no `--force`", "no schedule", "no interactive confirm" | Adopted: none added |

## Assumptions
- A1. "Referenced" ignores the report's state (open, done). Only `file_deleted_at` matters (DB open question 1).
- A2. `docs/spec-v1.md` needs no edit: l.208 and l.215 already describe this behaviour.
- A3. Contract for ADM-031 (built after this PR merges), to record in its plan. Delete the Drive file first, then set
  `file_deleted_at` or delete the row. If it marks or deletes first and Drive then fails, the sweep removes the file
  after the grace period, so nothing leaks. A live row whose file is already gone is harmless here. ADM-031 may reuse
  `SweepRecorder`'s audit style but must not widen this Protocol.
- A4. The runbook text says to run the sweep where both Google and Postgres are reachable: the running API container
  (`docker exec org-admin-api /app/.venv/bin/python -m app.cli attachments-sweep`; `deploy.md` l.41 names the
  `org-admin-api` container). The network layout lives in the deployment repo and was not checked; Ming confirms.
- A5. ADM-055 (video) must keep its files in `bug_report_attachments`, or extend the checker: a file in any other table
  looks like an orphan here. ADM-049 (staff delete) is safe in either order. Note it in their plans.
- A6. Hotspots: no ticket in `IN_PROGRESS`/`REVIEW`/`DONE` shares these files (ADM-007 does not). ADM-031 will edit
  `app/cli.py`, `bug_reports/repository.py`, `audit/actions.py` and `docs/deploy.md`, but builds after this PR merges.
- A7. `Size: S` still fits: Medium tier, no High path, under about 400 changed lines.
- Follow-ups (not in this diff):
  - F-a: `_record` (`bug_reports/service.py:368-372`) discards the Drive file on any commit failure, including one that
    committed but lost its acknowledgement. Once this ticket ships, leaving it to the sweep is safer.
  - F-b: validate `app_key` against `_APP_KEY_RE` in `list_files` (ADM-027 💭 4); `field(repr=False)` on
    `StoredFile.file_id`.
  - F-c: catch non-Drive exceptions in the delete loop and print the partial list; DB-clock floor.

## Blocking questions
**Q1. Match by literal pair or by file id?** The ticket says "matches `(attachment_id, drive_file_id)` pairs". Read
literally, a Drive file whose id is on a live row but whose `appProperties.attachment_id` differs is "unreferenced" and
is deleted for good, although the row still uses it. `drive_file_id` is globally unique, so the file id alone identifies
the row. The two readings differ only in this mismatch case; every acceptance criterion holds under both.
- **Default: match by file id; a mismatch is kept and counted** (never deleted). The stated purpose ("an orphan whose
  attachment id also exists on a row is still found") is met.
- Alternative: literal pairs, mismatch deleted.

**Q2. Wrong or restored database guard (scope extension, about 15 product lines).** With an empty or unrelated database
every Drive file older than 48 h is a candidate. A young deployment has fewer files than `--max-deletes` (100), so the
cap does not help, and deletes are permanent.
- **Default: yes, overlap guard only.** `--apply` refuses when there are candidates but no listed aged file matches any
  live row. No bypass flag. Cost: a store holding only orphans (for example after ADM-031 purged everything) cannot be
  swept until one live attachment is older than the grace period. It does not catch a restored older database; that is
  covered by the runbook rule (docs), which is in the plan either way.
- Alternative (a): the report-witness guard too. Not recommended: it deadlocks with ADM-031 (see above).
- Alternative (b): no guard, runbook only.

**Q3. Audit rows for `--apply` (R4; not in the ticket text, about 60 product lines).** The ticket and ADM-027 are silent,
but R4 says every mutating admin action is audited, and the other purge commands are.
- **Default: yes, two counts-only rows** (`attachment_sweep.started`, committed before the first delete;
  `attachment_sweep.finished`). Drive and Postgres cannot share a transaction, so R4's "same transaction" becomes
  write-ahead; ADR-0018 records this.
- Alternative (a): also log every deleted attachment id, in chunked rows of at most 500 (the consult's preference; more
  code and rows).
- Alternative (b): no audit in this ticket; Ming accepts the R4 exception, recorded in ADR-0018.

## Split proposal
None with the defaults. If Ming picks Q2 (a) plus Q3 (a), the ticket exceeds about 400 changed lines: ship the base plus
[Q2] first, and [Q3] as a follow-up ticket merged before the first production `--apply`.
