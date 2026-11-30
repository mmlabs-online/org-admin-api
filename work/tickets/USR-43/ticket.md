# USR-43: Expose `X-Request-ID` in identity CORS

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P3 |
| Size | XS |
| Areas | api, auth, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Browser clients can report the request id of a failed identity call.

## Scope reference
`docs/spec-v1.md` §5.8; USR-08 review follow-up (`app/core/cors.py:39`).

## Scope
- Add `X-Request-ID` to the identity policy's exposed headers.

## Out of scope
- Other exposed headers.

## Acceptance criteria
- [ ] Identity responses to an allowed origin expose `Retry-After` and `X-Request-ID`; others unchanged.

## Technical notes
- Risks / open questions: —

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C10). Scope taken as confirmed by that answer.

## Handoff
