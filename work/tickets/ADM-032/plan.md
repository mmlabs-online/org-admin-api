Status: READY

# Plan — ADM-032: Bug reports — guide for app teams

## Scope summary
Ticket scope (ticket.md): "A section in `docs/consumers.md`: request shapes for submit and attachment upload, required headers (`X-MM-App`, credentials), limits and allowed types, client-side EXIF stripping (canvas re-encode), error codes, per-file failure handling, privacy note about screenshots." Reference: `docs/spec-v1.md` §5.12 (submit side, limits, EXIF, OQ35 per-file failures). Docs only; no code, no tests, no schema.

Spec facts the guide relies on: line 163 (cookie class, `mm_device`, Origin, `X-MM-App`; signed in, active, verified, member of the app), line 170 (`admin` cannot be a target), line 169 (page URL reduced to scheme+host+path), line 174 (reporters cannot list or view their reports), line 200 (OQ35), line 218 (apps strip EXIF; the API does not re-encode).

**Spec vs shipped divergence (the guide follows shipped, ADR-0023).** Spec lines 174/200 say the submit response carries the per-attachment outcome. Shipped: submit (`POST /api/v1/auth/bug-reports`) is text only and returns `{id, status, created_at}`; each image is a separate `POST /api/v1/auth/bug-reports/{report_id}/attachments`. "Per-file failure handling" is therefore the client handling each upload's own response. The guide must say so plainly.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | The guide matches the shipped endpoints (paths, fields, codes) checked against OpenAPI. | `make dev`, open `/openapi.json` (or `/docs`); compare every path, field, header and code in the new section against operations `POST /api/v1/auth/bug-reports` and `POST /api/v1/auth/bug-reports/{report_id}/attachments`. Cross-check the facts table in Approach step 2 against the cited source lines. |
| 2 | States the limits (≤ 5 images, ≤ 5 MB, PNG/JPEG/WebP/GIF) and that video is not supported yet. | Read the section: `MAX_ATTACHMENTS_PER_REPORT = 5` (service.py:197), `MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024` (attachments/store.py:18), four types (auth_router.py:90). Video sentence present. |
| 3 | Includes a minimal fetch example for submit and upload. | Reviewer runs both snippets in a browser console from a registered local origin against a local server (Test plan: manual), or at least checks they use `credentials: "include"`, `X-MM-App`, `account_id`, raw body with `Content-Type: image/...`. |

## Ming verification after merge
None (the guide is checked locally against the shipped API). Optional: an app team (ricotdin) builds the form from the guide.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `docs/consumers.md` | Add one section `## Reporting a bug (bug reports, ADM-028, ADM-030, ADR-0019, ADR-0023)`; insert after "Accounts and joining an app" (ends before `## Verifying (backend) checklist`, currently line 602). Add `bug reports` to the cookie-class call list in "Calling the identity API from the browser" (line 41) only if it reads naturally: one added item, nothing else. | Ticket scope | No |

No other file is touched.

## Data model / migration
None.

## API contract
None (documenting existing endpoints). Facts verified from code for the guide:

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/api/v1/auth/bug-reports` (auth_router.py:36) | JSON `BugReportCreate` (schemas.py:34): required `account_id` (UUID), `description` (1..5000 chars after trim, no control chars except `\n \r \t`; text.py:8,30); optional `org_id` (UUID), `page_url` (http/https, ≤ 2048, query/fragment/userinfo dropped; text.py:53), `app_version` (printable ASCII 1..64; text.py:47), `user_agent` (1..512, no controls; text.py:12). Unknown fields refused (`extra="forbid"`). | 201 `{id, status, created_at}`; `status` is `open` initially; `Cache-Control: no-store` | 401 `session_invalid`; 403 `email_unverified`, `not_member` (`details.join_available`), `org_access_denied`, `app_header_required`, `origin_not_allowed` (also for `X-MM-App: admin`, deps.py:10); 422 `validation_error`, `org_not_supported`; 429 `rate_limited`, `bug_report_daily_limit`, `bug_report_open_limit` (`details.limit`) | Cookie class: `__Host-mm_device` + Origin + `X-MM-App` |
| POST | `/api/v1/auth/bug-reports/{report_id}/attachments?account_id=<uuid>` (auth_router.py:107; `account_id` is a required query param, line 124) | Raw image bytes as body, `Content-Type: image/png\|jpeg\|webp\|gif`, `Content-Length` required (set by the browser for a Blob/File body); no multipart, no filename. One file per request. Stored type is from magic bytes and must equal the declared type (service.py:287-289, image_types.py). Min 12 bytes. | 201 `{id, content_type, size_bytes, created_at}` | 401 `session_invalid`; 403 `email_unverified`, `origin_not_allowed`, `attachment_upload_denied` (not the reporter / other app / unknown report: one answer), `attachment_upload_closed` (`details.reason` = `report_done` or `window_expired`); 409 `attachment_limit_reached` (`details.limit` 5); 411 `length_required`; 413 `payload_too_large`; 415 `unsupported_media_type` (bad or mismatched type, or < 12 bytes); 422 `validation_error`, `attachment_incomplete` (body shorter than `Content-Length`, disconnect, or stalled past 30 s; upload.py); 429 `rate_limited` (`Retry-After`), `attachment_upload_busy` (`Retry-After: 5`); 503 `attachment_storage_unavailable` (`details.retryable`; `Retry-After: 30` only when retryable) | same |

Other facts: the upload window is `bug_report_attachment_window_seconds`, default 900 s (15 min) from report creation, range 60..86400 (config.py:89); do not promise 15 min as fixed, say "about 15 minutes by default". Rate limits are defaults from config.py:79-89 (submit: 3 per user per 60 s, 10 per user per day, 10 open per user per app, 20 per IP per hour; upload: 10 per user per 60 s, 60 per IP per hour); say "defaults, may change" and rely on `Retry-After`. Responses to cross-origin pages: `Retry-After` is exposed (cors.py:39); preflight allows only `Content-Type` and `X-MM-App` headers and GET/POST (cors.py:34-41), so the client must not send other custom headers.

## Tests to write
None (docs only). Manual test from the ticket: follow the guide against a local server (see Approach step 5). `make check` must stay green (no code changed; run it to confirm no stray edits).

## Approach
1. Read `docs/consumers.md` lines 35-62 and 510-600 once to copy the house style (headings, error tables with `| status code | meaning |`, first-person "your app" voice, links to ADRs).
2. Write the section with these parts, using only facts from the tables above (re-open the cited source lines while writing; do not trust this plan blindly if code differs):
   - **Overview**: who can report (signed in, active, verified email, member of the app; `admin` not a target); two calls: submit text, then upload each image to the returned `id`; reporters cannot list or read their reports; no email on completion (spec line 174).
   - **Headers and credentials**: `credentials: "include"`, `X-MM-App: <your key>`, registered page origin; cookie is `__Host-mm_device` (cookies.py:12; note CLAUDE.md/R3 call it `mm_device`, use the shipped name and cross-link the existing "Calling the identity API from the browser" section). `Content-Type: application/json` for submit; the image type for upload. Session cookie may rotate; no `Authorization` header.
   - **Submit**: request/response tables, field limits, page URL reduction, the `account_id` comes from `GET /accounts` (link existing section "Listing the accounts on this browser").
   - **Upload**: request shape, limits (≤ 5 images, ≤ 5 MB each, PNG/JPEG/WebP/GIF, video not supported yet), window, sequential uploads recommended (`attachment_upload_busy` / per-user limit), no filename.
   - **EXIF**: the API does not re-encode (image_types.py docstring; spec line 218). Apps must strip metadata client-side: draw to a canvas and `canvas.toBlob(cb, "image/jpeg"|"image/png"|"image/webp", quality)`; note that this drops animation for GIF (send GIF as PNG/WebP still, or upload the original only if the app accepts the risk) and keep the output under 5 MB; the declared type must be the re-encoded type.
   - **Error table** for both calls (codes above) with the client action for each (retry vs stop vs tell the user).
   - **Per-file failure handling**: the report exists once submit returns 201; a failed upload never removes it. Show "report sent" and list which files failed; retry only retryable codes (`429`, `503` with `details.retryable: true`, honour `Retry-After`); do not retry `409`, `413`, `415`, `403 attachment_upload_closed`; `422 attachment_incomplete` may be retried once. An orphan Drive file from a failed upload is swept server-side, not a client concern (do not promise timing; ADM-030b is unmerged, so say nothing about it).
   - **Privacy note**: screenshots can show other people's data, emails or secrets; stored in a Google Drive account outside the mmlabs database; deleted 90 days after the report is marked done, reports deleted 365 days after creation (spec lines 190-191); tell users before they attach; blur/crop UI is the app's choice.
   - **Minimal examples**: one `fetch` for submit, one for upload (a Blob/File body), plus a short loop that uploads files one by one and collects failures. Keep each under ~15 lines.
3. Verify against OpenAPI: run the server, open `/openapi.json`, and tick every path, parameter, schema field and response code. Where `_UPLOAD_ERRORS` in auth_router.py:74 says 401 for `email_unverified`, the real status is 403 (`EmailUnverifiedError` extends `PermissionDeniedError`, tokens/errors.py:10); the guide uses 403. Do not edit the router (R7); see Blocking questions Q1.
4. Run `make check`.
5. Manual test: `make db-up migrate dev`, sign up and verify a user, join a local app, run the two snippets from a page on the registered local origin (same host name on both sides, see consumers.md line 56); confirm the 201s and at least one failure (a 6th image → 409, or a text file → 415).
6. Commit: `ADM-032: document bug report submit and upload for app teams`.

Rules: R7 (docs only, nothing else in the diff), R10 (no new feature claims; no video), R5 (examples use placeholders, no secrets or real ids).

## Specialist input used
None (fast lane, no consult).

## Assumptions
- No hotspot conflict: ADM-030b (attachments sweep CLI) and ADM-031 do not mention `docs/consumers.md` in their tickets; batch 2026-11-30-1 treats them as independent. If another ticket edits `docs/consumers.md`, expect a trivial rebase (the new section is one contiguous block).
- Rate-limit numbers and the upload window are config defaults; the guide marks them as defaults.
- The guide documents shipped behaviour (separate per-file upload), not spec lines 174/200 wording about a combined submit response. If Ming wants the spec reworded, that is a separate `docs/spec-v1.md` change (product-manager), not in this ticket.
- GIF canvas re-encode loses animation; the guide states it as a limitation rather than inventing a server feature.

## Blocking questions
None blocking; Status stays READY. Scope extensions Ming may want, each with the default applied (the default is "do not do it in this ticket"):
1. `_UPLOAD_ERRORS` in `app/modules/bug_reports/auth_router.py:75` lists `email_unverified` under 401 but the code returns 403 (OpenAPI description only). Fix it? Default: no; the guide states 403 and a `debt` issue is filed for the one-line router fix (keeps this ticket docs only, R7).
2. Spec §5.12 lines 174/200 describe the per-attachment outcome in the submit response; shipped is one upload call per image. Update the spec wording? Default: no; guide follows shipped behaviour and notes it.
3. Cookie name: CLAUDE.md R3/R11 and spec line 163 say `mm_device`, the code uses `__Host-mm_device` (cookies.py:12). Default: guide uses `__Host-mm_device`, matching the existing consumers.md line 60; no doc elsewhere is changed.

## Split proposal
None. Expected diff: one docs section of roughly 150-250 lines.
