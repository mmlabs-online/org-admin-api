# Security review — ADM-030b

Saved by the orchestrator (the appsec agent is read-only at REVIEW).

## Attempt 1 (appsec-engineer, 2026-11-30)

**Verdict: PASS.** No blockers and nothing that must be fixed before merge; notes and follow-ups only.

Scope: `git diff origin/main...HEAD` on `claude/cool-curie-lxye91`. Targeted tests run against `org_admin_test_impl` (`tests/test_attachments_sweep.py`, `tests/test_attachments_sweep_db.py`, `tests/test_cli_attachments.py`): 46 passed. `ruff check` on the changed app files is clean.

### What was checked and found sound
- **Fail-closed order in `app/modules/attachments/sweep.py`.** The sweep lists, then checks, then deletes.
  - Any checker exception becomes `SweepRefused("reference_check_failed")` with `from None`, so nothing is deleted. A failure on a later chunk is covered by T9.
  - The refusals run in this order: `no_overlap` (l.114), then `too_many`, then the `started` audit row (l.127, failure becomes `audit_failed`), and only then the first delete. Nothing is deleted on any of these paths.
  - The grace floor holds in two places: `MIN_GRACE` in the service constructor, and the CLI's `_digits(…, 24, 8760)`. `--max-deletes` stays limited to 1–10000.
- **Matching by Drive file id** (`old: dict[str, SweepItem]`) removes the old problem where two files with the same attachment id overwrote each other (ADM-027 note 3).
  - A live row whose attachment id differs is kept and counted (Q1 default).
  - Rows with `file_deleted_at` set do not protect their file (T5).
  - `drive_file_id` is NOT NULL and unique (`app/modules/bug_reports/models.py:138,150`), so no NULL-row edge case exists.
- **SQL** (`app/modules/bug_reports/repository.py`, `live_files`): parameterized `IN` in chunks of 500, two columns only, no string building. R1 holds: `attachments/` imports no ORM, and the adapter lives in `bug_reports/attachment_sweep.py`.
- **Session handling:**
  - The checker uses `_cli_cleanup_scope` (no `begin()`, never commits, closed before any Drive call).
  - The CLI engine keeps `hide_parameters=True`, `echo=False` and `NullPool`, and the `DB_ECHO` refusal is unchanged.
  - The scope is entered lazily: usage and not-configured errors never touch the DB (T11).
- **No leaks:**
  - Every refusal maps to a fixed message. An unknown reason now falls through to `MSG_SWEEP_UNEXPECTED` instead of being mislabelled "too many".
  - The outer `except Exception` never prints `str(exc)`. Drive errors print only the `DriveErrorCode` value.
  - Audit `changes` are counts plus `run_id`, `grace_hours`, `max_deletes` and `error_code` (a fixed enum value or `"unexpected"`). No Drive id, and no key that matches `_FORBIDDEN_KEY`.
  - Tests assert there is no DSN or `secret` in the output, and no Drive id in stdout, stderr, DEBUG logs or the audit JSON.
- **Write-ahead audit:**
  - `started` is committed in its own transaction before the first delete.
  - `finished` is written in `finally` with the real `result.deleted`. `error = "unexpected"` is set on `BaseException` before re-raising (l.140).
  - A failure writing `finished` sets `audit_incomplete` without hiding the original exception, and the CLI exits 1 after printing the deleted lines (l.148, T19).
  - Dry runs and runs with zero candidates write no rows (T18).

### Findings
- 💭 **The overlap guard is a weak signal** (`app/modules/attachments/sweep.py:114`). A single aged live row anywhere among the listed files satisfies it, so it does not protect against a database restored from an older dump that still shares some files. Ming accepted this in Q2, and `docs/deploy.md` covers it with the restore rule (grace ≥ hours since the dump + 24) and "never put production `GOOGLE_DRIVE_*` values in a drill environment". No change needed; operators must follow the runbook.
- 💭 **The audit recorder depends on how the command was called** (`app/cli.py:920`, `if apply and (own_checker or session_scope is not None)`). If a caller passes `reference_checker` without `session_scope`, `--apply` deletes with no audit rows. Only tests call `amain` this way today, and production always takes the `own_checker` path, so it is not exploitable. Possible hardening: build the recorder whenever `apply` is set and drop the condition (tests would then pass a `session_scope`), or add a comment that the audit-free path exists only for tests.
- 💭 **The no-Drive-ids test uses a fake checker** (`tests/test_cli_attachments.py:230-245`). Plan T12 said to extend it to the DB checker, but it still runs with the fake `Checker(live)`. The DB-backed refusal tests in `tests/test_attachments_sweep_db.py` assert there is no `postgresql`/`secret` in the output, and the audit test asserts there is no Drive id in `changes`. The gap is only that the DB path is not checked against `caplog` at DEBUG. Low risk (`hide_parameters=True`). Worth a one-line addition the next time this file changes.
- 💭 **Partial output on an unexpected error.** A non-Drive exception during the delete loop prints only `MSG_SWEEP_UNEXPECTED`, not the list of files already deleted. The `finished` row still records the count. Already follow-up F-c in the plan.

### Follow-ups (out of scope)
- F-a, F-b, F-c from the plan. F-b: validate `app_key` against `_APP_KEY_RE` in `list_files`, and `repr=False` on `StoredFile.file_id`.
- Clock check: compare Drive `createdTime` against the DB clock as well as the host clock (consult R6). Low priority.
- ADM-031 must follow contract A3 (delete the Drive file first, then set `file_deleted_at`). ADM-055 must keep its files in `bug_report_attachments` (A5).
- Before the first production `--apply`, Ming confirms which container reaches both Google and Postgres (A4, `docs/deploy.md`).
