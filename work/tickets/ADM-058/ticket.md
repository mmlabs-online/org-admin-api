# ADM-058: Keep app loggers enabled when Alembic loads its config

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | XS |
| Areas | db, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
"No secrets in logs" tests really see `app.*` logs.

## Scope reference
CLAUDE.md R5, R8; USR-03c and ADM-034 review follow-ups.

## Scope
- `disable_existing_loggers=False` in `migrations/env.py`; fix tests that only passed because logs were silent.

## Out of scope
- New log lines.

## Acceptance criteria
- [ ] A test shows an `app.*` logger stays enabled after the migration env runs.
- [ ] Existing no-secret log assertions pass with logs visible; any real leak found is reported, not hidden.

## Technical notes
- Risks / open questions: —

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C5). Scope taken as confirmed by that answer.
- 2026-11-30 (Ming, chat): P2 → P1, runs before ADM-052..055.

## Handoff
