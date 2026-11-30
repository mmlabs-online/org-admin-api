# ADM-049: Hide SQL parameters in runtime engine errors

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P2 |
| Size | XS |
| Areas | security, db |
| Gate | plan-approval |
| Depends on | ADM-048 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
SQLAlchemy errors raised by the runtime database engine never carry bound parameter values (emails, token hashes, password hashes), so no log line or traceback can print them.

## Scope reference
- CLAUDE.md R5 (no secrets, tokens or passwords in logs or error details) and R11 (never log full emails).
- Follow-up of ADM-048 (consult-security-architect.md finding 3 / Q1; security-review.md follow-up 2): the runtime engine in `app/db/session.py` has no `hide_parameters=True`, while the CLI engines already use it (`app/cli.py:244,261`). No spec section covers it; same scope basis as ADM-047/ADM-048 (owner-confirmed 2026-11-30).

## Scope
- The runtime engine (`app/db/session.py`) is created with `hide_parameters=True`.
- The Alembic engine (`migrations/env.py`) gets the same setting if the plan finds it can raise with parameters during deploy migrations.

## Out of scope
- asyncpg's own `DETAIL: Key (…)=(…)` server message (not controlled by `hide_parameters`; ADM-048 already keeps exception messages out of its log line).
- Other logging gaps (mid-stream download failures, BackgroundTasks, root-logger handler).

## Acceptance criteria
- [ ] A `DBAPIError` raised through the runtime engine has `[SQL parameters hidden due to hide_parameters=True]` instead of the bound values in `str(exc)`.
- [ ] A test inserts a duplicate unique value (e.g. an email) through the app session and asserts the value is absent from `str(exc)`.
- [ ] `DB_ECHO=true` SQL logging no longer prints parameter values (or the plan documents why it still may).
- [ ] Existing tests that inspect DBAPIError text still pass (or are updated with a reason).
- [ ] `docs/deploy.md` (or the CLI note) states that runtime and CLI engines hide parameters.

## Technical notes
- Files (likely): `app/db/session.py`, maybe `migrations/env.py`, a test, `docs/deploy.md`.
- High paths (DB session / migrations area) — plan-approval gate.
- Risk: debugging SQL errors locally gets harder; `DB_ECHO` debugging loses parameter values.

## Test plan
- Unit: duplicate-key insert through `SessionLocal` → `IntegrityError`, assert the email is not in `str(exc)`.
- Manual: none.

## Notes / answers from Ming

## Handoff
