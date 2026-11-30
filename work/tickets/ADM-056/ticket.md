# ADM-056: Root log handler for `app.*` INFO lines

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P2 |
| Size | S |
| Areas | security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Operational INFO lines that `docs/deploy.md` relies on reach the container log.

## Scope reference
CLAUDE.md R5; ADM-047 plan Q3 follow-up. No spec section covers logging.

## Scope
- Configure a handler for `app.*` loggers at startup.

## Out of scope
- Structured logging, request duration.

## Acceptance criteria
- [ ] An `app.*` INFO line reaches stderr/stdout under the image CMD; no duplicate lines.
- [ ] The access-log query-string filter (ADM-047) and the 500 logging (ADM-048) still hold.
- [ ] No emails, tokens or secrets in the newly visible lines (checked per call site).

## Technical notes
- Risks / open questions: First check production logs (Ming) to confirm the lines are missing.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C2). Scope taken as confirmed by that answer.

## Handoff
