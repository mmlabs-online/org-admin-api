# ADM-031: Bug reports — retention purge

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
| Created | 2026-11-19 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/org-admin-api/pull/118 |

## Goal
Bug-report data does not grow forever and screenshots (PII) are not kept longer than needed.

## Scope reference
`docs/spec-v1.md` §5.12 Retention (OQ29).

## Scope
- Extend the cleanup CLI: delete Drive files 90 days after a report's `handled_at` (a reopened report keeps them until done again) and mark their rows deleted; delete reports 365 days after creation (rows and remaining files).
- Dry-run by default, batched, summary counts only; audited like the existing purges.

## Acceptance criteria
- [ ] Attachments of reports done > 90 days ago are deleted in Drive and marked; reopened or recent ones are kept.
- [ ] Reports older than 365 days are deleted with their attachments.
- [ ] Dry-run changes nothing; `--apply` does; a Drive failure leaves the row for the next run and is counted.
- [ ] No content, Drive ids or emails in output or logs.

## Technical notes
- Files: cleanup CLI module, bug_reports repository, tests; `docs/deploy.md` (schedule).

## Test plan
- CLI tests with backdated rows and the fake Drive.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): bug-report tickets prioritised; P3 → P1.
- Plan approved (2026-11-30, batch 2026-11-30-1). Ming, chat: "duyệt hết; câu 1–10 theo mặc định".
- 2026-11-30: Batch questions 4-7, all by default: (Q1) separate `bug-reports-purge [--apply]`, `cleanup` unchanged; (Q2) no code guard, runbook warning plus a `debt` follow-up; (Q3) accept the sweep refusal when only orphans are left, run the sweep before the purge; run in the API container as ADM-030b A4. The plan already assumes these defaults, so no re-plan is needed: read its `Status: BLOCKED` as READY. Build only after the ADM-030b PR is merged.

## Handoff

### 2026-11-30 — claude — BLOCKED
- Agent calls: 3, tokens ~303k total (database-optimizer 46k, security-architect 125k, planner opus 132k).
- Done: consult notes and plan.md (Status BLOCKED on Q1-Q3, each with a default); predicted tier medium, no migration.
- In progress / next: Ming answers Q1-Q3 and approves the plan in batch 2026-11-30-1; build only after the ADM-030b PR is merged (shared `app/cli.py`, `audit/actions.py`, `docs/deploy.md`).
- Gotchas: Q3 is answered together with ADM-030b Q2; plan line numbers predate ADM-030b; Ming steps after merge are listed in the plan.

### 2026-11-30 — claude — DONE
- Agent calls: 3, tokens ~234k total (implementer×1 sonnet 116k, reviewer×1 opus 64k, appsec-engineer×1 54k).
- Done: built on cloud branch `claude/cool-curie-lxye91` after ADM-030b merged (#117); review PASS and appsec PASS (two 🟡, listed for Ming in the PR) on attempt 1; PR #118 opened.
- In progress / next: Ming decides the two appsec 🟡 (exit code on locked skips; per-file audit rows), merges #118, then the deployment choice and cron.
- Gotchas: CI lint red on main from the kit file `.github/scripts/risk_tier.py` (pre-existing). Nothing is due in production before ~90 days after the first done report with an image.
