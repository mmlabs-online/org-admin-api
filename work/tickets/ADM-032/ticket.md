# ADM-032: Bug reports — guide for app teams

| Field | Value |
|---|---|
| State | IN_PROGRESS |
| Priority | P1 |
| Size | S |
| Areas | api |
| Gate | none |
| Depends on | ADM-030 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-11-19 |
| Claimed by | claude@2026-11-30T10:47:28Z |
| PR | — |

## Goal
App teams (ricotdin, tudocuatui, …) can add a "report a bug" form that works the first time.

## Scope reference
`docs/spec-v1.md` §5.12 (submit side, limits, EXIF, OQ35 per-file failures).

## Scope
- A section in `docs/consumers.md`: request shapes for submit and attachment upload, required headers (`X-MM-App`, credentials), limits and allowed types, client-side EXIF stripping (canvas re-encode), error codes, per-file failure handling, privacy note about screenshots.

## Acceptance criteria
- [ ] The guide matches the shipped endpoints (paths, fields, codes) checked against OpenAPI.
- [ ] It states the limits (≤ 5 images, ≤ 5 MB, PNG/JPEG/WebP/GIF) and that video is not supported yet.
- [ ] It includes a minimal fetch example for submit and upload.

## Technical notes
- Docs only.

## Test plan
- Manual: follow the guide against a local server.

## Notes / answers from Ming
- 2026-11-30 (Ming, chat): bug-report tickets prioritised; P3 → P1.
- Plan approved (2026-11-30, batch 2026-11-30-1). Ming, chat: "duyệt hết; câu 1–10 theo mặc định".
- 2026-11-30: Batch questions 8-10, all by default: (1) router text not fixed here, `debt` issue; (2) spec §5.12 not reworded; (3) the guide uses `__Host-mm_device`.

## Handoff

### 2026-11-30 — claude — PLANNING (plan READY, waiting for the batch approval)
- Agent calls: 1, tokens ~54k (planner sonnet, fast lane).
- Done: plan.md (Status READY, docs only).
- In progress / next: batch approval in 2026-11-30-1; then build (independent of ADM-030b and ADM-031).
- Gotchas: `_UPLOAD_ERRORS` in the router says 401 for `email_unverified`; see the plan for what the guide must say.
