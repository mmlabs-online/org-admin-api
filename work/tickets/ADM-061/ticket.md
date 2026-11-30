# ADM-061: Global request body size cap (413)

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P3 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
No route reads an unbounded body.

## Scope reference
CLAUDE.md R6 (413 `payload_too_large`); USR-05b and ADM-028 follow-ups.

## Scope
- Default cap for all routes, with higher limits only where a route already sets its own.

## Out of scope
- Changing existing per-route caps.

## Acceptance criteria
- [ ] An oversize body answers 413 in the R6 envelope, with and without `Content-Length`.
- [ ] Attachment upload and release routes keep their own limits.

## Technical notes
- Risks / open questions: Must allow ADM-055 (50 MB video).

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C8). Scope taken as confirmed by that answer.

## Handoff
