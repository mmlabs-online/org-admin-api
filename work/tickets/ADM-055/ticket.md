# ADM-055: Bug reports: video attachments (upload and staff download)

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | M |
| Areas | api, db, security |
| Gate | plan-approval |
| Depends on | ADM-031, ADM-054 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-30 |
| Claimed by | — |
| PR | — |

## Goal
Reporters can attach a short video; staff can view it.

## Scope reference
`docs/spec-v1.md` §5.12 and §5.7 (owner note 2026-11-30); OQ24 (MP4/WebM/MOV, at most 50 MB per file).

## Scope
- Accept MP4/WebM/MOV on the attachment route, type by magic bytes, with a migration for the type and size constraints.
- Staff download with the same safe headers as images.
- Update the app guide (ADM-032).

## Out of scope
- Transcoding, thumbnails, malware scanning.

## Acceptance criteria
- [ ] Allowed types up to 50 MB are accepted; wrong content 415, oversize 413.
- [ ] The migration has a working `downgrade()`; `alembic check` is clean.
- [ ] Retention purge, sweep and staff delete cover videos.
- [ ] Download streams without buffering the whole file.

## Technical notes
- Risks / open questions: Answered below (2026-11-30): max video length, videos per report, HTTP range support for seeking; Drive storage is shared with TuDoCuaTui.

## Test plan
- Automated tests for each acceptance criterion; `make check`.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): "đưa tất cả ticket liên quan nhóm feature Bug reports vào backlog và đẩy ưu tiên" — pulled from spec §5.7 Later into the backlog at P1. Reverses the 2026-11-19 deferral.
- 2026-11-30 (Ming, chat): "ok" to the proposed default — 1 video per report, at most 60 seconds, no seeking (no range support). For PLAN: the API has no duration check today; decide whether the 60 s limit is enforced by the API or only by the app.

## Handoff
