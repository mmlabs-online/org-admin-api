# USR-45: App credential scope `mail:send` and an introspection endpoint for mail-service

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | M |
| Areas | api, auth, security, db |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-07 |
| Claimed by | claude@2026-12-07T04:10:04Z |
| PR | https://github.com/mmlabs-online/org-admin-api/pull/126 |

## Goal
mmlabs apps (simap, calechip, and org-admin-api itself for identity mail) authenticate to the shared mail-service with an
org-admin-api app credential. org-admin-api stores keys hash-only, so mail-service needs a server-side way to verify a
key: a new `mail:send` scope and an introspection endpoint that only mail-service can call. This unblocks mail-service
MAIL-006 and any public deployment of mail-service.

## Scope reference
- Requested by mail-service (spaceM issue #81): `mmlabs-online/mail-service` `docs/spec-v1.md` decision M5, risk R3 and
  §6.3 "Authentication".
- `CLAUDE.md` R3 class 4 (machine credentials); ADR-0016, ADR-0021 (one scope per key; `admin` app holds only
  `releases`), ADR-0022, ADR-0025 (runtime scopes).
- ⚠️ No section of `docs/spec-v1.md` covers serving another service's credentials. The plan adds a short dated line to
  the spec and a new ADR; Ming confirms at the plan gate.

## Scope
- New runtime scope `mail:send`. No org-admin-api route accepts it (it is only ever introspected); issuable for any
  enabled app. ADR: the `admin` app (org-admin-api) may also hold `mail:send`, because org-admin-api sends its identity
  mail through mail-service (amends the `admin` = `releases`-only rule of ADR-0021 §11 / ADR-0022 §1).
- New runtime scope `credentials:introspect`, issuable only for the app with key `mail-service` (refused for any other
  app, `admin` included).
- `POST /api/v1/app-credentials/introspect` with JSON `{"token": "mmak_…"}` → `200 {"active": true, "app_key": "…",
  "scope": "mail:send"}` or `200 {"active": false}`. Class 4 route; caller = a `credentials:introspect` key.
  - Reports `active: true` only for an unrevoked `mail:send` key of an enabled app. Every other token (unknown,
    malformed, revoked, other scope, disabled app, deployer key) is the same `{"active": false}`: never says why.
  - The token is never logged, audited or echoed; constant-time hash compare as the existing credential check.
  - Per-IP limit before auth and per-key limit after auth; `Cache-Control: no-store`; no CORS.
  - Audit: no row per successful introspection (hot path, cached 60 s by mail-service); denied calls audited as other
    class-4 routes. The planner confirms the audit choice.
- One migration: extend the `scope_valid` CHECK with both scopes; reversible `downgrade()` (refuses or documents rows
  that use the new scopes).
- Route in `APP_CREDENTIAL` of `tests/test_route_auth_classes.py`; R3 class 4 text in `CLAUDE.md`; contract in
  `docs/consumers.md`.

## Out of scope
- Registering the `mail-service` app and issuing the keys in production (Ming's step, added to `work/ming-todo.md`
  after merge).
- Any change in mail-service (MAIL-006 there consumes this).
- Token exchange / JWT for mail-service (spec alternative, rejected in mail-service §6.3).

## Acceptance criteria
- [ ] A `mail:send` key can be issued for a normal app and for `admin`; a `credentials:introspect` key only for
  `mail-service` (other apps → the existing refusal error); `limits:write` rules unchanged.
- [ ] Introspection with a `credentials:introspect` key returns `active: true`, `app_key`, `scope` for an active
  `mail:send` key, and the same `{"active": false}` body for unknown, malformed, revoked, wrong-scope, disabled-app and
  deployer tokens.
- [ ] Calling introspection with any other key type or scope, an admin JWT or no auth → 401/403 as R3 class 4; a
  `mail:send` key is accepted on no org-admin-api route (route-class registry test).
- [ ] Rate limits (per IP before auth, per key after auth) tested; `Cache-Control: no-store`; no token value appears in
  logs, audit rows or error bodies (asserted with a fake key).
- [ ] Migration upgrade/downgrade round-trip; `uv run alembic check` clean.
- [ ] New ADR, R3 text, spec line and `docs/consumers.md` contract added.

## Technical notes
- Files: `app/modules/app_credentials/` (models, service, deps, router, schemas), migration, `CLAUDE.md` R3,
  `docs/adr/NNNN-mail-service-introspection.md`, `docs/spec-v1.md`, `docs/consumers.md`,
  `tests/test_route_auth_classes.py`.
- Risks: introspection is an oracle for key validity — limited to `mail:send` keys and to the one `mail-service`
  caller, rate-limited. A leaked `credentials:introspect` key lets its holder test `mail:send` keys; revocable at once.
- Interaction with USR-41 (failed-auth limit before app-credential auth): the planner checks the order; failed
  introspections (`active: false`) are not auth failures of the caller.

## Test plan
- API tests per criterion; route-class registry test; migration round-trip.

## Notes / answers from Ming
- Plan approved (2026-12-07, batch 2026-12-07-1) — Ming: "duyệt hết, mặc định". Q1 (spec scope, ADR-0031, `admin` may hold `mail:send`): yes. Q2 (mail-service contract: stale-on-error ≤ 15 min, 60 s negative cache, non-200 = `auth_unavailable`; MAIL-006 follow-up): yes.
- 2026-12-07 (orchestrator): created from spaceM#81 at Ming's request ("kết nối repo org-admin-api rồi tạo ticket run
  bên đó"). Kept as one ticket (M): the scope and the endpoint share one migration and one ADR.

## Handoff
- 2026-12-07 — claude — BLOCKED (plan approval). Done: 4 consults (api-platform, identity-access, security-architect, database-optimizer), plan READY, tier high. Next: build after "Plan approved". Gotchas: main CI red on ruff for kit-owned `.github/scripts/risk_tier.py` (separate fix PR); `.env.example` is deny-listed for agents.
- 2026-12-07 — claude — DONE. Attempt 1: implementer (sonnet), reviewer PASS (opus), appsec no 🔴 (opus). After review the orchestrator fixed 🟡 R3 text in CLAUDE.md and 🟡 the "token never logged" test (loggers disabled by Alembic fileConfig; now re-enabled in the test and the log line asserted). Follow-ups: spaceM#111 (mail-service contract), #112 (admin-pan scopes), #113 (caplog blind after fileConfig), #114 (422 key-name echo, rollback note). Ming: M-16 register `mail-service` + issue keys after deploy; M-17 add 6 `CREDENTIAL_INTROSPECT_*` names to `.env.example`. Agents: 4 consults, planner, implementer, reviewer, appsec = 8 calls.
- 2026-12-07 — claude — MERGED by Ming (PR #126). Next: deploy (migrate first), then M-16 and M-17.
