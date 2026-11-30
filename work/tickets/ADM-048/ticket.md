# ADM-048: Catch-all exception handler returning the R6 envelope

| Field | Value |
|---|---|
| State | IN_PROGRESS |
| Priority | P2 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-29 |
| Claimed by | claude@2026-11-30T02:04Z |
| PR | — |

## Goal
An unexpected server error answers 500 in the one error shape `{"error": {"code", "message", "details"}}` instead of Starlette's plain-text "Internal Server Error", without leaking internals.

## Scope reference
- CLAUDE.md R6 ("One error shape … via `app/core/errors.py`") and R5 (no secrets in error details).
- Follow-up of ADM-026 (security-review.md follow-up 1): today `app/core/errors.py:257-260` registers handlers only for `AppError`, `RequestValidationError` and `HTTPException`. No spec section covers it; owner to confirm it is in v1 scope.

## Scope
- A handler for any unhandled `Exception` returns 500 with code `internal_error`, a fixed generic message and `details: null`.
- The full exception (type, traceback) is logged on the server with the request id; nothing of it goes to the client.
- Existing handlers and their responses are unchanged.

## Out of scope
- Mapping specific database errors to other status codes.
- The unused `app_debug` setting (separate follow-up).

## Acceptance criteria
- [ ] A route that raises an unexpected exception returns 500 with `{"error": {"code": "internal_error", "message": <fixed>, "details": null}}` and `Content-Type: application/json`.
- [ ] The response body contains no exception text, SQL, traceback or input values.
- [ ] The server log records the exception with the request id.
- [ ] `AppError`, validation (422) and `HTTPException` responses are unchanged (existing tests pass).
- [ ] CORS headers on the 500 match those on other errors for allowed origins, or the plan documents why not.
- [ ] OpenAPI / `docs/consumers.md` mention `internal_error`.

## Technical notes
- Files (likely): `app/core/errors.py`, possibly `app/main.py`, tests, `docs/consumers.md`; CLAUDE.md R6 code list if `internal_error`/500 is added there.
- High path (`app/core/`) — plan-approval gate.
- Risks: Starlette's `ServerErrorMiddleware` runs outside `CORSMiddleware`; a 500 may lose CORS headers. The handler must not swallow `asyncio.CancelledError` or break transaction rollback.

## Test plan
- Unit: a test-only route raising `RuntimeError` → 500 envelope; log captured with request id; no leak in body.
- Manual: none.

## Notes / answers from Ming
- 2026-11-29 (Ming): started `/run-batch ADM-047 ADM-048 --auto-merge` right after the ticket summary asked to confirm v1 scope — taken as scope confirmed (recorded again at the approval round).
- 2026-11-30 (Ming, chat): "duyệt hết; câu 1–11 theo mặc định" — v1 scope confirmed (Q10).
- Plan approved (2026-11-30, batch 2026-11-29-1); all blocking questions answered with the plan defaults.

## Handoff
