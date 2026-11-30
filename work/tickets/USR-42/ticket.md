# USR-42: Purge stale sessions, login failures and invitations

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P2 |
| Size | M |
| Areas | auth, security, db |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Expired identity data does not grow forever.

## Scope reference
`docs/spec-v1.md` §5.8; CLAUDE.md R11; USR-04d and USR-06b follow-ups; ADR-0014 (invitation retention).

## Scope
- Batched, dry-run-capable cleanup for expired device/account sessions, old `login_failures`, and expired or closed `org_invitations`.

## Out of scope
- Join requests (USR-22).
- Audit log (ADM-004c).
- Scheduling (Ming).

## Acceptance criteria
- [ ] Only rows past their retention are deleted; live sessions, active backoff and pending invitations are kept.
- [ ] Dry run changes nothing; output is counts only.
- [ ] Audited like the existing purges.

## Technical notes
- Risks / open questions: Open for Ming at PLAN: retention days per table.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C4). Scope taken as confirmed by that answer.

## Handoff
