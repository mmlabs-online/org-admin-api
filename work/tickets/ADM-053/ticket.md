# ADM-053: Bug reports: staff alerts on new reports

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | ADM-052 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Staff hear about a new report without watching admin-pan.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ31, D3.

## Scope
- Alert staff when a report is created, through the channel Ming chooses.

## Out of scope
- Per-app assignment or escalation.

## Acceptance criteria
- [ ] A new report triggers the alert after commit; an alert failure never fails the submit.
- [ ] A burst of reports is throttled or digested.
- [ ] The alert holds ids and app key only, no description or attachment content.

## Technical notes
- Risks / open questions: Answered below (2026-11-30): channel (email digest, immediate email, chat webhook) and recipients.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.
- 2026-11-30 (Ming, chat): "ok" to the proposed default — one email digest per day to holders of `admin:bug-reports:write`. For PLAN: the API has no scheduler today, so say what triggers the digest; the "new report triggers the alert" criterion becomes "new reports appear in the next digest".

## Handoff
