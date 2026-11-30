# ADM-049: Bug reports: staff delete of a report or an attachment

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | S |
| Areas | api, db, security |
| Gate | plan-approval |
| Depends on | ADM-030, ADM-031 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Staff can permanently remove a report or one attachment (e.g. a screenshot with other people's data) without waiting for retention.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ28, OQ29 (deletes are permanent).

## Scope
- Staff Bearer DELETE for a report (with its attachments) and for one attachment.
- Drive files are deleted for good; audited in the same transaction (R4), ids and status only.

## Out of scope
- Retention purge (ADM-031).
- Reporter-side delete.

## Acceptance criteria
- [ ] DELETE answers 204; 404 for unknown ids; 401/403 covered by tests.
- [ ] A Drive failure never leaves a row pointing at a deleted file without the deleted marker; retry is safe.
- [ ] One audit entry per delete, without description, content or Drive ids.

## Technical notes
- Risks / open questions: Answered below (2026-11-30): which permission (`admin:bug-reports:write`, a new key, or `admin:*`)?

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.
- 2026-11-30 (Ming, chat): "ok" to the proposed default — delete needs `admin:*` (permanent).

## Handoff
