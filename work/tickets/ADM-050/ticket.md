# ADM-050: Bug reports: reporter "my reports" view

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | S |
| Areas | api, auth, security |
| Gate | plan-approval |
| Depends on | ADM-029 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
A signed-in user can list their own reports in an app and see the status.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ27.

## Scope
- Cookie-class read under `/api/v1/auth/bug-reports` (R3 class 2, R11 checks), limited to the caller's own reports in the app bound by `X-MM-App`.

## Out of scope
- Editing, replying to or deleting a report.
- Emails (ADM-052).

## Acceptance criteria
- [ ] Returns `Page[T]` of the caller's own reports for that app only; another user's or app's report is never visible.
- [ ] The staff resolution note and the handler are never returned.
- [ ] 401/403/Origin tests as for other cookie routes; rate-limited.
- [ ] R3 text and the auth-class registry test list the route; decision recorded.

## Technical notes
- Risks / open questions: Answered below (2026-11-30): does the reporter see their own attachments, or only text and status?

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.
- 2026-11-30 (Ming, chat): "ok" to the proposed default — the reporter sees text and status only, no attachments.

## Handoff
