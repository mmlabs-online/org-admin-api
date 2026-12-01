## Attempt 1 — 2026-11-30
Verdict: REWORK

### Checks (run by reviewer)
- `uv run ruff check app tests migrations` — All checks passed (exit 0).
- `uv run ruff format --check app tests migrations` — 459 files already formatted (exit 0).
- `uv run mypy app` — Success: no issues found in 219 source files (exit 0).
- `make lint` full — not run; red on main only for the kit file `.github/scripts/risk_tier.py` (pre-existing, not in this diff).
- pytest (instead of the manual run, see AC 3): `uv run pytest -q tests/test_bug_reports_submit.py tests/test_bug_report_attachments_upload.py` against local Postgres 16 — 95 passed. These API tests drive both endpoints through the HTTP client with cookie, `Origin` and `X-MM-App` and assert the codes the guide lists (e.g. `not_member` test_bug_reports_submit.py:319, `bug_report_daily_limit` :415, `bug_report_open_limit` :455, `email_unverified` 403 on upload test_bug_report_attachments_upload.py:374-375, `attachment_upload_busy` + `Retry-After: 5` :430-431).
- `uv run python -m app.cli openapi --output <scratch>` — exported and compared (see AC 1).

### Acceptance criteria
- [ ] The guide matches the shipped endpoints (paths, fields, codes) checked against OpenAPI. Paths, the required `account_id` query parameter, the `X-MM-App` header, the request body content types (`application/json`; `image/png|jpeg|webp|gif`), the response bodies (`BugReportCreated` = id/status/created_at; `BugReportAttachmentRead` = id/content_type/size_bytes/created_at), the field rules (text.py:8-12, 17, 53-70) and the status codes all match the OpenAPI export and the code. I checked every error `code` in the table against its class: `session_invalid` (sessions/errors.py:10), `email_unverified` 403 and `not_member` 403 with `details.join_available` (tokens/errors.py:10-18, service.py:132), `org_access_denied` / `org_not_supported` (tokens/errors.py:24-30, service.py:135-141), `app_header_required` / `origin_not_allowed` (auth/errors.py:31-35; `admin` gives `origin_not_allowed`, bug_reports/deps.py:10-13), every `attachment_*` code and `bug_report_daily_limit` / `bug_report_open_limit` with `details.limit` (bug_reports/errors.py:17-77), `rate_limited` / `length_required` / `payload_too_large` / `unsupported_media_type` (core/errors.py:131-155), `validation_error` (core/errors.py:222). Limits and defaults match config.py:79-89, service.py:197-202 and image_types.py:9. Retention matches retention.py:29-30. The CORS statement matches cors.py:34-41. The criterion FAILS only because of Issue 1: the meaning given for `attachment_upload_busy` is wrong.
- [x] It states the limits (≤ 5 images, ≤ 5 MB, PNG/JPEG/WebP/GIF) and that video is not supported yet. Evidence: docs/consumers.md:659-661, matching `MAX_ATTACHMENTS_PER_REPORT = 5` (service.py:197) and `MAX_ATTACHMENT_BYTES`.
- [x] It includes a minimal fetch example for submit and upload. Evidence: docs/consumers.md:620-628 (submit) and 644-654 (upload), both with `credentials: "include"` and `X-MM-App`, with a raw `Blob` body for the upload. Nobody ran them in a browser (there is no browser or Docker here). The behaviour they depend on is covered by the 95 passing API tests above, and the CORS preflight test (`test_cors_preflight_allows_upload`) passes.

### Issues
#### Issue 1 — 🔴 blocker — factual error in the guide (AC 1)
- **Where**: docs/consumers.md:665-666 and docs/consumers.md:709
- **Expected**: `attachment_upload_busy` is a **server-wide** capacity limit. The process accepts at most 8 uploads in flight from all users together (`MAX_INFLIGHT_UPLOADS = 8`, app/modules/bug_reports/service.py:201; one shared `asyncio.Semaphore` in app/main.py:104; ADR-0023 line 36 says "no free slot is 429 `attachment_upload_busy`, `Retry-After: 5`"). It has nothing to do with whether the same user has another upload running.
- **Actual**: line 665-666 says "A second upload for the same user while one is running answers 429 `attachment_upload_busy`". Line 709 says "Another upload is running". An app team will read this as "upload sequentially and you never get busy". In fact any client can get busy under load, and two parallel uploads from one user do not cause it.
- **Fix instruction**: keep "Upload sequentially" but give the real reason, the per-user rate limit (10 per minute by default). For example: "Upload sequentially; the per-user limit is about 10 uploads a minute." Then state busy correctly, either in that bullet or only in the table. Line 709 becomes: `| 429 \`attachment_upload_busy\` | upload | The server is handling too many uploads right now (\`Retry-After: 5\`): wait, then retry. |`. Change nothing else.

### Rules (CLAUDE.md)
No violations found. R7: the diff is `docs/consumers.md` plus the ticket's own work files (ticket.md, plan.md, impl-log.md), all in the plan, with no code changes. R5: the examples use placeholders only (`ricotdin`, `1.4.2`), with no secrets or real ids.

### Blockers from review agents
None.

### Nits (do not block)
- docs/consumers.md:682: the comment says "GIF becomes PNG", but WebP (and any type other than JPEG) also becomes PNG. Suggested comment: "anything but JPEG becomes PNG".
- docs/consumers.md:685: `canvas.toBlob` can call back with `null` (for example on a canvas that is too large). A one-line `if (!blob)` note would help, or leave it as it is.
- docs/consumers.md:710: `bug_report_daily_limit` subclasses `RateLimitedError`, so it carries `Retry-After` and `details.retry_after`: the seconds until the oldest report leaves the 24 h window (service.py:148-152). The guide could say the app may show "try again later" with that time.

### Follow-ups (out of scope)
- Already recorded by the implementer: in `_UPLOAD_ERRORS` (app/modules/bug_reports/auth_router.py:74), `email_unverified` is listed under 401, but the code and tests answer 403 (`debt` issue, Ming's default).
- Same block: the 403 description omits `app_header_required` and `email_unverified`, and the submit route's `responses` gives no code list at all. A `debt` OpenAPI-description fix could go with the item above.

## Attempt 2 — 2026-11-30
Verdict: PASS

### Checks (run by reviewer)
- `uv run ruff check app tests migrations` — All checks passed.
- `uv run ruff format --check app tests migrations` — 459 files already formatted.
- `uv run mypy app` — Success: no issues found in 219 source files.
- `make lint` full not run: red on main only for kit file `.github/scripts/risk_tier.py` (pre-existing, out of scope).
- Diff vs origin/main touches no code (`app`, `tests`, `migrations` unchanged); only docs/consumers.md and ADM-032 work files.

### Acceptance criteria
- [x] Guide matches shipped endpoints. Issue 1 fixed: docs/consumers.md:665-667 now says upload sequentially because of the per-user limit (about 10 a minute, matching the upload limit in the rate-limits bullet), and that `attachment_upload_busy` means the server is handling too many uploads at once (`Retry-After: 5`). Line 710 states the same. This matches `MAX_INFLIGHT_UPLOADS = 8` (service.py:201), the shared semaphore (main.py:104) and ADR-0023 line 36. The rest was verified in attempt 1 and unchanged.
- [x] Limits and no-video statement: unchanged, still present.
- [x] Fetch examples: unchanged.

### Issues
None.

### Rules (CLAUDE.md)
No violations.

### Nits (do not block)
- Attempt 1 nits remain optional (GIF-to-PNG comment wording, `toBlob` null, daily-limit `Retry-After`).

### Follow-ups (out of scope)
- Attempt 1 follow-ups stand (OpenAPI `_UPLOAD_ERRORS` lists `email_unverified` under 401 while code answers 403).
