# ADM-051: Bug reports: open-report counts on the dashboard and the Apps screen

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | S |
| Areas | api, db |
| Gate | plan-approval |
| Depends on | ADM-029 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Staff see how many reports are open per app without opening the list.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ32; §5.9 (dashboard stats).

## Scope
- Additive open-report counts: per app in the dashboard stats document and on the staff apps list.

## Out of scope
- admin-pan screens (other repo).
- Trends over time.

## Acceptance criteria
- [ ] Counts match the staff list filtered by `status=open` and the app.
- [ ] Additive only; no breaking change in v1 (R9); no N+1 queries.
- [ ] 401/403 tests.

## Technical notes
- Risks / open questions: Answered below (2026-11-30): who may see the counts (`admin:stats:read` / `admin:apps:read`, or also `admin:bug-reports:read`)?

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.
- 2026-11-30 (Ming, chat): "ok" to the proposed default — no new permission; `admin:stats:read` (dashboard) and `admin:apps:read` (Apps list) cover the counts.

## Handoff
