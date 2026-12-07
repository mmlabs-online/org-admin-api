# USR-41: Check the failed-auth limit before app-credential authentication

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | S |
| Areas | auth, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
An IP over the failed-auth limit can no longer cause authentication work or denied audit rows.

## Scope reference
ADR-0022; CLAUDE.md R3 class 4 (per-IP limit before auth). ADM-042 security-review 🟡.

## Scope
- Non-counting bucket check before `authenticate` in `RequireAppCredential.__call__` (`app/modules/app_credentials/deps.py`).

## Out of scope
- Limit values.

## Acceptance criteria
- [ ] Over the limit: 429 with no authentication call and no new denied audit row (regression test fails before the fix).
- [ ] Below the limit: responses and counting unchanged.

## Technical notes
- Risks / open questions: —

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "theo mặc định" — ticket approved for the backlog (candidate C1). Scope taken as confirmed by that answer.
- 2026-11-30 (Ming, chat): P2 → P1, runs before ADM-052..055.

## Handoff
- 2026-12-07 — claude (from USR-45) — note only: USR-45 added a second class-4 dependency (`RequireServiceCredential`) sharing `AppCredentialAuth._authenticate` in `app/modules/app_credentials/deps.py`. Put the non-counting failure-bucket pre-check in `_authenticate` so both dependencies get it (USR-45 appsec 💭3).
