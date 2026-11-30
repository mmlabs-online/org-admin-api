# ADM-030b: Bug reports: wire the attachment sweep to the attachment table

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | db, security |
| Gate | plan-approval |
| Depends on | ADM-030 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-20 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/org-admin-api/pull/117 |

## Goal
`attachments-sweep --apply` can delete Drive files that no attachment row references, so orphans from failed or timed-out uploads are cleaned up. Split out of ADM-030 (Ming, batch 2026-11-20-1, Q8).

## Scope reference
`docs/spec-v1.md` §5.12 (attachment storage, sweep); ADR-0018 (attachment storage); ADR-0023 (bug-report attachments); ADM-027 security review 💭3; ADM-030 plan split section.

## Scope
- A DB-backed `ReferenceChecker` over `bug_report_attachments` that matches `(attachment_id, drive_file_id)` pairs (not attachment id alone), so an orphan whose attachment id also exists on a row is still found.
- Wire it into `python -m app.cli attachments-sweep` so `--apply` is no longer refused; keep dry-run default, the 24 h grace floor, `--max-deletes` and the owner marker.
- Rows with `file_deleted_at` set count as unreferenced for their Drive file.

## Out of scope
- Retention purge of reports and attachments (ADM-031).

## Acceptance criteria
- [ ] Dry run lists only unreferenced files older than the grace period; `--apply` deletes exactly those (fake Drive tests).
- [ ] A Drive file whose attachment id exists but with a different file id is treated as unreferenced.
- [ ] A reference-check failure aborts with nothing deleted.
- [ ] No Drive ids in CLI output or logs.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): bug-report tickets prioritised; P3 → P1.
- Plan approved (2026-11-30, batch 2026-11-30-1). Ming, chat: "duyệt hết; câu 1–10 theo mặc định".
- 2026-11-30: Batch questions 1-3 and 7, all by default: (Q1) match by Drive file id, a mismatch is kept and counted; (Q2) overlap guard only, plus the restore rule in the runbook; (Q3) two counts-only audit rows, `started` committed before the first delete; (A4) run in the API container, Ming confirms the network before the first production run. The plan already assumes these defaults, so no re-plan is needed: read its `Status: BLOCKED` as READY.

## Handoff

### 2026-11-30 — claude — BLOCKED
- Agent calls: 3, tokens ~261k total (database-optimizer 31k, security-architect 97k, planner opus 132k).
- Done: consult notes and plan.md (Status BLOCKED on Q1-Q3, each with a default); predicted tier medium.
- In progress / next: Ming answers Q1-Q3 and approves the plan in batch 2026-11-30-1; then `/run-batch --resume` in an environment with make, uv, Postgres and gh (this machine has none).
- Gotchas: A4 (where the sweep runs in production) needs Ming's confirmation; ADM-031 builds only after this PR is merged.

### 2026-11-30 — claude — DONE
- Agent calls: 3, tokens ~226k total (implementer×1 sonnet 97k, reviewer×1 opus 70k, appsec-engineer×1 59k).
- Done: built on cloud branch `claude/cool-curie-lxye91` (cherry-picked the plan commits from `ticket/ADM-030b`); review PASS and appsec PASS on attempt 1; PR #117 opened.
- In progress / next: Ming reviews and merges PR #117; then `/run-batch --resume` builds ADM-031 (depends on this) and ADM-032.
- Gotchas: `make lint` is red on main before this ticket (ruff flags kit file `.github/scripts/risk_tier.py`; CI lint red since at least 2026-11-27); checks ran with lint scoped to `app tests migrations`. Production `--apply` waits for M-1 and Ming's A4 network check.
