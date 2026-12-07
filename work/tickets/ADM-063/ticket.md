# ADM-063: Keep ETags strong behind Cloudflare: send Cache-Control no-transform, and tighten If-Match

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | M-14 (plan approval); M-13 (release `main`, independent of this ticket); manual Cloudflare check after deploy (see Test plan) |
| Attempts | 0 |
| Created | 2026-12-02 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/org-admin-api/pull/120 |

## Goal
admin-pan can save with `If-Match` in production: every API response says `Cache-Control: no-store, no-transform`,
so Cloudflare no longer compresses the JSON and weakens the strong `ETag` (`W/"…"`), which today disables "Mark done"
on every bug report. Also close the blank-`If-Match` gap and document the `ETag` header on 412 responses.

Requested by admin-pan PAN-046b / PAN-047 (admin-pan ADR 0009); PAN-044 will send `If-Match` on organizations,
entitlements and role permissions too.

## Scope reference
- `docs/spec-v1.md` lines 41/72 (ADM-024, owner 2026-11-19): strong ETag from `updated_at`, optional `If-Match`
  (strong comparison, `*` = any), 412 `precondition_failed` with the current ETag; line 60 (USR-24, role permissions).
- CLAUDE.md R6 (412 is already an error code), R9 (no breaking change inside v1).
- Implemented in `app/core/etag.py` (`parse_if_match`), `app/core/errors.py` (`PreconditionFailedError`),
  `app/core/cors.py` (`DynamicCORSMiddleware` adds `no-store` only when `Cache-Control` is missing).
- Decision: no Cloudflare dashboard rule ("Respect strong ETags" needs a cache rule with "Eligible for cache" on an
  authenticated API); the fix lives in the API.

## Scope
1. One place (middleware or shared helper) guarantees `no-transform` on every response, including CORS preflights,
   errors and attachment content: missing header → `no-store, no-transform`; a handler's `no-store` →
   `no-store, no-transform`; any other handler value keeps its directives and gains `no-transform`.
2. `parse_if_match`: a present but blank `If-Match` (empty, only whitespace, only commas/whitespace) is a failed
   precondition → 412 `precondition_failed` (not "no precondition"). Absent header and `*` unchanged.
3. OpenAPI: every 412 response raised via `PreconditionFailedError` lists the `ETag` response header.

## Out of scope
- Any Cloudflare configuration change.
- Changing ETag formats (`version_etag`, `strong_etag`) or making `If-Match` required.
- The `main` release itself (Ming's step, M-13; agents never push `release/*`).
- admin-pan changes.

## Acceptance criteria
- [ ] GET and PATCH/PUT on each ETag resource (bug report, organization, entitlement, role permissions) answer with
      `Cache-Control` containing both `no-store` and `no-transform`, and a strong `ETag` matching `^"[0-9]+"$`.
- [ ] Responses without an ETag — a list, an error (404/422), a CORS preflight, attachment content — also carry
      `no-transform`; handlers that set `no-store` themselves end up with `no-store, no-transform`.
- [ ] `If-Match: ""` and `If-Match: " , "` on a PATCH → 412 `precondition_failed` with the current `ETag`, nothing
      changed; no `If-Match` → unconditional as today; a weak tag → 412 as today; `*` → succeeds as today.
- [ ] The OpenAPI snapshot shows the `ETag` header under every 412 response of the ETag endpoints.
- [ ] `make check` is green; the spec note for ADM-024 records the blank-`If-Match` rule.
- [ ] After deploy (Ming, recorded under Handoff): through Cloudflare,
      `curl -s -D - -o /dev/null -H 'Accept-Encoding: gzip, br' -H 'Authorization: Bearer <staff token>' https://api.mmlabs.online/api/v1/bug-reports/<id>`
      shows no `content-encoding` and `etag: "<digits>"` (no `W/`).

## Technical notes
- Files: `app/core/cors.py` (or a new small middleware in `app/core/`), `app/core/etag.py`, `app/core/errors.py` /
  the OpenAPI response helper for 412, routers that set `Cache-Control` by hand (bug reports, attachments,
  auth, join requests, rbac, stats, usage, deployer credentials, audit export) only if the central place cannot
  normalise them, `docs/spec-v1.md` (ADM-024 note), tests (`tests/test_etag.py`, CORS tests, OpenAPI snapshot).
- High path (`app/core/**`) → plan approval.
- Open questions for the plan:
  - **412 vs 428** for a blank `If-Match`: recommend **412** (already in R6 and the spec; 428 would add a new code).
  - **Role catalog** `GET /api/v1/apps/{key}/roles` (public, D17) sends `Cache-Control: no-cache` with a content
    hash ETag and 304 support. "No-store unless stricter" would turn it into `no-store` and defeat app caches.
    Recommend keeping `no-cache` and only adding `no-transform` there (and on any other route with its own value).
  - Order with `DynamicCORSMiddleware` and the catch-all 500 handler (ADM-048): the guarantee must also cover
    responses produced by exception handlers and preflights that short-circuit the app.
- Risks: `no-transform` turns off Cloudflare compression for the API (bigger JSON over the wire; acceptable for an
  admin API). Clients that relied on a blank `If-Match` meaning "unconditional" now get 412 — none known.

## Test plan
- Unit: `parse_if_match` for `[""]`, `[" , "]`, `[" "]`, `[",,"]` (blank → 412 marker), `None`/`[]` (absent →
  `None`), `"*"`, weak tag.
- API: `Cache-Control` and `ETag` assertions for the four ETag resources (GET + PATCH/PUT); `no-transform` on a list,
  a 404, a 422, a preflight, attachment content, the role catalog; blank `If-Match` → 412 on at least the bug report
  and organization PATCH; OpenAPI snapshot.
- Manual (Ming, after deploy): the curl above; then in admin-pan "Mark done" is enabled and saves.

## Notes / answers from Ming
Waiting for Ming: plan approval (High tier). Confirm decisions D-a…D-f in plan.md.
Plan approved (2026-12-02) — Ming, in chat; decisions D-a…D-f as written in plan.md.

## Handoff

### 2026-12-02 — claude — BLOCKED
- Agent calls: 3 (api-platform-engineer×1 ~43k, security-architect×1 ~46k, planner×1 opus)
- Done: consults (api, security) saved; plan.md READY: new `app/core/cache_control.py` middleware (outermost), blank `If-Match` → 412 in `app/core/etag.py`, `ETag` header on every 412 via `app/core/openapi.py`, spec note; ~36 test files get a one-line `Cache-Control` update.
- In progress / next: Ming approves the plan (M-14) and decisions D-a…D-f → `/run ADM-063` implements.
- Gotchas: worked on the session branch `claude/focused-knuth-ydbjbf` (environment mandate), not `ticket/ADM-063`; board row updated on this branch, not on `main` (no push to `main` from this session). Usage metrics PATCH is a fifth ETag resource (D-d). A blank `If-Match` must reach FastAPI as `[""]` — first test checks it.

### 2026-12-02 — claude — DONE
- Agent calls: 3 this run (implementer×1 sonnet ~85k, reviewer×1 opus ~62k, appsec-engineer×1 ~45k); earlier: consults ~89k, planner ~65k.
- Done: attempt 1 implemented (fec1a7a); review PASS; security review PASS (no blockers); PR https://github.com/mmlabs-online/org-admin-api/pull/120.
- In progress / next: Ming reviews and merges #120; after merge release (M-13), run the Cloudflare curl plus a blank `If-Match: ""` check through Cloudflare, confirm "Mark done" in admin-pan, record results here.
- Gotchas: `make check` lint is red only because of kit-managed `.github/scripts/risk_tier.py` (already red on `main`). Board row updated on the session branch, not on `main`.
