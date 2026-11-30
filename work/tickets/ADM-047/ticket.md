# ADM-047: Strip query strings from the access log

| Field | Value |
|---|---|
| State | IN_PROGRESS |
| Priority | P2 |
| Size | S |
| Areas | security |
| Gate | plan-approval |
| Depends on | USR-28 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-29 |
| Claimed by | claude@2026-11-30T01:15Z |
| PR | — |

## Goal
Keep full emails and other filter values out of our own access log: the uvicorn access log line records the method, path and status, never the query string.

## Scope reference
- CLAUDE.md R5 ("no secrets, tokens or passwords in code, logs or error details") and R11 ("never log … full emails").
- Follow-up of USR-28 (consult-security-architect.md recommendation 2; owner Q14 2026-11-27: separate ticket, High). No spec section covers logging; owner to confirm it is in v1 scope.

## Scope
- The container's access log drops the query string for every route (`GET /api/v1/users?email=…` logs as `GET /api/v1/users`).
- The rest of the access line (client IP, method, path, status, duration if logged today) stays as it is.

## Out of scope
- Cloudflare / cloudflared / proxy logs (not controllable from this repo).
- Request-body logging (none today).
- Changing GET `email` (admin-pan moves to `POST /users/search`, USR-28).

## Acceptance criteria
- [ ] A request with a query string (e.g. `GET /api/v1/users?email=a@b.c`) produces an access-log line without `?` or the email.
- [ ] The path, method and status still appear in the access-log line.
- [ ] The change applies to every route, not only `/api/v1/users`.
- [ ] Application loggers and the request-id behaviour are unchanged.
- [ ] `docs/deploy.md` says what the access log contains.

## Technical notes
- Files (likely): `Dockerfile` CMD (`--no-access-log` or a log config) and/or `app/core/` (access-log middleware or a `uvicorn.access` filter), `app/main.py`, `docs/deploy.md`, tests.
- High paths (`app/core/`, release/runtime config) — plan-approval gate.
- Risks: uvicorn's default access logger formats from `scope["query_string"]`; a filter must not break `make dev` (`--reload`).

## Test plan
- Unit: capture the access logger (re-enable loggers disabled by Alembic `fileConfig`) and assert no query string.
- Manual: after deploy, `docker compose logs` shows `GET /api/v1/users` without `?email=`.

## Notes / answers from Ming
- 2026-11-29 (Ming): started `/run-batch ADM-047 ADM-048 --auto-merge` right after the ticket summary asked to confirm v1 scope — taken as scope confirmed (recorded again at the approval round).
- 2026-11-30 (Ming, chat): "duyệt hết; câu 1–11 theo mặc định" — v1 scope confirmed (Q10).
- Plan approved (2026-11-30, batch 2026-11-29-1); all blocking questions answered with the plan defaults.

## Handoff
