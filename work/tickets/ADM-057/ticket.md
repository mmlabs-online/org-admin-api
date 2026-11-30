# ADM-057: `hide_parameters=True` on the runtime database engine

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | S |
| Areas | db, security |
| Gate | plan-approval |
| Depends on | ADM-048 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Database errors never print bound parameter values (emails, hashes).

## Scope reference
CLAUDE.md R5; ADM-048 plan Q3 follow-up.

## Scope
- Set the flag on the engine in `app/db/session.py`, as the CLI engine does.

## Out of scope
- Other engine settings.

## Acceptance criteria
- [ ] A test forces a DB error on the runtime engine and finds no parameter value in `str(exc)`.

## Technical notes
- Risks / open questions: —

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C3). Scope taken as confirmed by that answer.
- 2026-11-30 (Ming, chat): P2 → P1, runs before ADM-052..055.

## Handoff
