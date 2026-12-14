# ADM-068: Apps: optional `admin_url` on AppCreate / AppUpdate / AppRead

| Field | Value |
|---|---|
| State | DONE |
| Priority | P2 |
| Size | M |
| Areas | db, api, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | Answers to spec §8 OQ97–OQ103 (PLAN uses the proposed defaults if unanswered) |
| Attempts | 0 |
| Created | 2026-12-14 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/org-admin-api/pull/127 |

## Goal
Store and return an optional https link to each app's own admin UI, validated against the app's own origins, so
admin-pan can show an "Open admin panel" link per app without inventing URLs.

## Scope reference
- `docs/spec-v1.md` §5.18 "App admin URL" (added 2026-12-14; scope decided by the owner through admin-pan Q17–Q21),
  §5.3 dated note, §8 OQ97–OQ103 (open).
- Requested by admin-pan, admin-pan spec §5.4.1.
- D19 (origin normal form), G1 (changes to the `admin` app need `admin:*`).

## Scope
- `admin_url: string | null` on `AppRead` (list, get, write responses); optional on `AppCreate` (absent = null);
  optional on `AppUpdate` (`null` clears, absent leaves unchanged). Present in `/openapi.json`.
- Validation per §5.18: https only, max 2048, host (origin, per OQ98) among the app's resulting origins, loopback only
  outside production (staging per OQ100), URL shape per OQ99.
- Guard for later origins changes per OQ97 on every origins write path (PATCH, CLI `register`, CLI
  `set-admin-origins` if the `admin` app may carry an `admin_url`, OQ101).
- Migration: one nullable column with a working `downgrade()`.
- Audit: `admin_url` before/after in the existing app create/update entries.

## Out of scope
- Reachability check at write time (Q20).
- More than one URL per app; deriving the URL from origins.
- Exposing `admin_url` on public endpoints (role catalog unchanged); setting it via the manifest or a CLI option.
- admin-pan UI changes (cross-repo follow-up: open the link with `rel="noopener noreferrer"`).

## Acceptance criteria
- [ ] `GET /api/v1/apps` and `GET /api/v1/apps/{key}` return `admin_url` (null when unset); the field and its
      description appear in `/openapi.json`.
- [ ] `POST /api/v1/apps` accepts an optional valid `admin_url`; `PATCH /api/v1/apps/{key}` sets it, and `null` clears it.
- [ ] An invalid `admin_url` (not https, over 2048 chars, userinfo, host not among the app's resulting origins,
      loopback in staging/production) is refused with 422 in the R6 envelope, with a `details` entry for field
      `admin_url` and a stable reason (§5.18).
- [ ] An origins change that would leave the stored `admin_url` without a matching origin is handled as OQ97 decides
      (proposed: 409, reason `admin_url_origin_in_use`, unless the same PATCH also sets or clears `admin_url`), on the
      API and the CLI.
- [ ] Changing `admin_url` writes its before/after values in the app's audit entry, in the same transaction.
- [ ] Permissions unchanged: read `admin:apps:read`, write `admin:apps:write` (OQ103); the `admin` app follows OQ101
      and G1. Tests cover 401/403.
- [ ] Alembic migration adds the column with a working `downgrade()`; `alembic check` shows no drift; `make check` green.

## Technical notes
- Files (from the software-architect consult, 2026-12-14): `app/modules/rbac/{models,schemas,service,router}.py`,
  `app/modules/rbac/origins.py` (or a new `admin_url.py` helper), `app/modules/audit/diff.py` (`APP` allowlist),
  `app/cli.py` (register refusal), a new migration, tests, `docs/identity-architecture.md` data model.
- High paths: `migrations/**`, `app/modules/rbac/**` → plan approval; appsec review triggered.
- POST `/apps` does not pass `app_env` to the service today (PATCH does); pass it from the router, do not import
  settings into the service.
- Risks: parser confusion — reject `@`, `\`, `%` in the authority and any whitespace/control chars; parse with
  `urlsplit` and check the netloc by hand; normalize host/port through `normalize_origin`. A non-admin app can hold
  a loopback origin in production today, so the loopback check on `admin_url` must be explicit.
- Open questions: OQ97–OQ103 (spec §8). The consult recommends forbidding `admin_url` on the `admin` app (422
  `admin_app_not_allowed`); the spec proposes allowing it (OQ101) — Ming decides.

## Test plan
- Unit: URL normalization/validation helper (scheme, length, userinfo, backslash, percent, IDN, trailing dot, port).
- API: happy path create/get/list/patch, clear with null, each 422 reason, origins-removal case (OQ97), 404 unknown
  app, 401/403, `admin` app case (OQ101), audit before/after.
- CLI: `register` with origins that drop the `admin_url` origin.
- Manual: `/openapi.json` shows `admin_url` on AppRead/AppCreate/AppUpdate.

## Notes / answers from Ming
Waiting for Ming: plan approval (High tier)
- 2026-12-14 Ming: C3 (OQ99) — refuse query strings in `admin_url`. C4 (OQ101) — forbid `admin_url` on the `admin` app (422 `admin_app_not_allowed`); C5 is therefore moot. Other assumptions (C1, C2, C6–C9) as proposed.
- Plan approved (2026-12-14), with the C3/C4 changes above.

## Handoff
### 2026-12-14 — claude — BLOCKED
- Agent calls: 4, tokens ~246k total (database-optimizer×1 sonnet 34k, api-platform-engineer×1 sonnet 51k, security-architect×1 opus 57k, planner×1 opus 103k; in/out split not reported)
- Done: consults (db, api, security) saved; plan.md READY; gate plan-approval (High paths `app/modules/rbac/**`, `migrations/**`) → BLOCKED, M-18 added.
- In progress / next: Ming confirms C1–C9 in plan.md (notably C3 query strings, C4 `admin` app, C5) and writes "Plan approved (YYYY-MM-DD)"; then `/run ADM-068` implements.
- Gotchas: run on the session branch `claude/sleepy-thompson-nkfcbf` (environment-mandated), not `ticket/ADM-068`; board row not updated on `main` (this session may push only to its branch). Prepare step (DB) skipped — not needed before the gate.
### 2026-12-14 — claude — DONE
- Agent calls: 5 since plan approval, tokens ~380k (planner×1 opus 55k, implementer×1 sonnet 87k, reviewer×1 opus 79k, appsec-engineer×1 opus 60k; in/out split not reported)
- Done: plan amended with Ming's C3/C4; implemented (attempt 1, ac4d6e9); review PASS (make check 4870 passed, alembic check clean); security review PASS; PR https://github.com/mmlabs-online/org-admin-api/pull/127.
- In progress / next: Ming reviews and merges PR 127; record OQ97–OQ103 answers in spec §8; admin-pan follow-ups.
- Gotchas: session branch `claude/sleepy-thompson-nkfcbf` (environment-mandated) also carries the spec idea commit, the board row and M-18; board not synced on `main` separately. Local PostgreSQL 16 (no Docker).
