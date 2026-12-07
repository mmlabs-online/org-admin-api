# ADM-066: Deployment repo: report deploy results to the release log for the remaining apps

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P2 |
| Size | S |
| Areas | security |
| Gate | none |
| Depends on | ADM-036, ADM-037 (MERGED) |
| Needs Ming | M-3 (`MMLABS_DEPLOYER_CREDENTIAL` in `mmlabs-online/deployment`, already used by deploy-simap) |
| Attempts | 0 |
| Created | 2026-12-07 |
| Claimed by | — |
| PR | — |

## Goal
Every deploy of an mmlabs app updates its release in the org-admin-api release log, so the admin-pan
Releases screen shows which version is live and whether its deploy succeeded, for every app, not only
simap, org-admin-api, ricotdin and tudocuatui.

## Scope reference
- `docs/release-log.md` → "Deploy report: `PUT /api/v1/apps/{key}/releases/{environment}/{version}/deployment`"
  and "Copy-paste: `deploy-<app>.yml` step in the deployment repo" (ADM-036, ADM-037).
- Work happens in **`mmlabs-online/deployment`** (no board of its own); this ticket tracks it here, as
  ADM-037 did. Reference implementations: `deploy-simap.yml`, `deploy-org-admin-api.yml`,
  `deploy-ricotdin-v2.yml`, `deploy-tudocuatui.yml` (commits 2d9922b, 7b34b19 on 2026-12-06).

## Scope
Add the deploy-report step (warning only, `if: always()`, `continue-on-error: true`, credential through a
0600 header file, only the HTTP status printed) to:
- `deploy-admin-pan.yml` → app key `admin-pan`.
- `deploy-stoktok.yml` → app key `stoktok`.
- `deploy-site.yml` → app key of the landing site (`site` unless Ming registers it under another key).
- `deploy-calechip.yml` → app key `calechip` (production only).
- `deploy-mail-service.yml` → app key `mail-service`, only if that workflow exists by then; otherwise note it
  as a follow-up for whoever adds it.

## Out of scope
- `deploy-calechip-staging.yml` (staging versions are `sha-<7>`; separate decision).
- Infra workflows (`deploy-postgres`, `deploy-proxy`, `deploy-pgadmin`, `deploy-recordin`).
- The app-side `release-log` jobs (ADM-067, mail-service MAIL-014, stoktok STK-099; calechip and admin-pan
  already/elsewhere).

## Acceptance criteria
- [ ] Each workflow in Scope reports `deployed` after a healthy deploy and `failed` after a failed one, to
      `PUT /api/v1/apps/<key>/releases/production/<version>/deployment`, with the run URL.
- [ ] The version sent is the one read from that app's `release.env` (same source the deploy uses).
- [ ] The step never fails or blocks the deploy (missing secret → `::notice::`, non-2xx → `::warning::`).
- [ ] The credential never appears in logs, arguments or files outside a 0600 temp file removed on exit.
- [ ] After the next deploy of each app, the job log shows `reported (HTTP 200|201)`, and the version shows
      as live on the admin-pan Releases screen.

## Technical notes
- Files (deployment repo): `.github/workflows/deploy-{admin-pan,stoktok,site,calechip}.yml`.
- Each app key must exist as an app row in org-admin-api, or the report gets 404 (see ADM-067 / M-2 for
  `admin-pan`; `stoktok`, `site`, `calechip` may need registering by Ming).
- Risk: deployment workflows are production deploy config (High tier in the deployment repo); Ming merges.

## Test plan
- Manual: `workflow_dispatch` / next real deploy of each app; check the job log line and the Releases screen.

## Notes / answers from Ming

## Handoff
- 2026-12-07 — claude — BACKLOG; created from the release-log audit: only deploy-simap, deploy-org-admin-api,
  deploy-ricotdin-v2 and deploy-tudocuatui report today; deploy-admin-pan v0.1.7 (2026-12-06) sent nothing.
- 2026-12-07 — claude (from USR-45) — note only: app `mail-service` is registered by Ming in M-16 (after USR-45 deploys); until then its deploy report has no app row.
