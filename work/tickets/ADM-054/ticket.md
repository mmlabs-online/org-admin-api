# ADM-054: Bug reports: Drive resumable upload client for video

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | M |
| Areas | architecture, security |
| Gate | plan-approval |
| Depends on | ADM-027, ADM-030 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
The attachment store can hold files above the 5 MB multipart limit.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ23, OQ24; ADR-0018.

## Scope
- Drive v3 resumable upload in the attachments adapter (plain `httpx`), streamed with a byte cap and an overall deadline.

## Out of scope
- Public routes and staff playback (ADM-055).

## Acceptance criteria
- [ ] A file up to 50 MB uploads through a resumable session against the fake Drive; an oversize or aborted stream leaves no tracked file.
- [ ] The body is never held whole in memory.
- [ ] Session URLs, tokens and Drive ids never reach logs or errors; hosts stay constant (no SSRF).
- [ ] Image uploads are unchanged.

## Technical notes
- Risks / open questions: Split of the video feature (larger than M) with ADM-055.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.

## Handoff
