# ADM-059: Per-run test database

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P2 |
| Size | S |
| Areas | db |
| Gate | none |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Parallel pytest runs (reviewer and appsec agents) no longer break each other.

## Scope reference
CLAUDE.md R8; follow-ups of USR-09, USR-16, ADM-028, USR-38.

## Scope
- Each pytest run uses its own database name, created and dropped by the test setup.

## Out of scope
- pytest-xdist inside one run.

## Acceptance criteria
- [ ] Two `make check` runs at the same time both pass.
- [ ] CI still works; no leftover database after a normal run.
- [ ] Never targets a non-test database.

## Technical notes
- Risks / open questions: —

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C6). Scope taken as confirmed by that answer.

## Handoff
