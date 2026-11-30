# ADM-062: Small cleanups: `app_debug`, `sort_clauses`, release 201 in OpenAPI

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P3 |
| Size | S |
| Areas | api |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Remove dead code and make OpenAPI match the release routes.

## Scope reference
CLAUDE.md R6, R9; ADM-026, ADM-037, ADM-048 follow-ups.

## Scope
- Remove unused `app_debug` (and its `.env.example` key) and `sort_clauses`.
- Declare 201 on both release PUT routes.

## Out of scope
- Behaviour changes.

## Acceptance criteria
- [ ] No reference to either name remains.
- [ ] OpenAPI lists 200 and 201 on both routes; runtime unchanged.

## Technical notes
- Risks / open questions: —

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C9). Scope taken as confirmed by that answer.

## Handoff
