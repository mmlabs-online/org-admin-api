# ADM-052: Bug reports: email the reporter when a report is done

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | M |
| Areas | api, db, security |
| Gate | plan-approval |
| Depends on | ADM-029 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
The reporter learns that their report was handled.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ27, D3 (Gmail SMTP limits).

## Scope
- Queue one email through the existing email module when staff mark a report done.

## Out of scope
- Sending the staff resolution note (staff-only, OQ25).
- Staff alerts (ADM-053).

## Acceptance criteria
- [ ] Marking done sends at most one email per done transition, after commit; a mail failure never fails the PATCH.
- [ ] Notification mail cannot consume the capacity needed by verification and reset mail (cap test).
- [ ] The email holds no description, note, attachment or token; no full email in logs.
- [ ] Disabled or unverified reporters get no mail.

## Technical notes
- Risks / open questions: Answered below (2026-11-30): share of the daily cap reserved for notifications; resend after reopen and done again; opt-out.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.
- 2026-11-30 (Ming, chat): "ok" to the proposed default — at most 50 notification mails per day (inside `email_daily_cap`), one mail per report (no second mail after reopen and done again), no opt-out yet.

## Handoff
