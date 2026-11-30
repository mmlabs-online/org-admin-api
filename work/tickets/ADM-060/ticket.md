# ADM-060: Audit log filter by `request_id`

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P3 |
| Size | S |
| Areas | api, db |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
admin-pan can show every audit entry of one bulk assignment batch.

## Scope reference
`docs/spec-v1.md` §5.4, §8 OQ79.

## Scope
- Exact-match `request_id` filter on the audit list and CSV export, plus an index.

## Out of scope
- Keyset pagination.

## Acceptance criteria
- [ ] List and export return only matching rows; combines with the other filters.
- [ ] Migration with a working `downgrade()`; `alembic check` clean.
- [ ] 401/403 and 422 tests.

## Technical notes
- Risks / open questions: OQ79 is still open in the spec: confirm the proposal at PLAN.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C7). Scope taken as confirmed by that answer.

## Handoff
