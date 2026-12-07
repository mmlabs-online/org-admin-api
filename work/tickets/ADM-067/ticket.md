# ADM-067: Landing site: record each release in the release log

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P3 |
| Size | XS |
| Areas | security |
| Gate | none |
| Depends on | ADM-034, ADM-037 (MERGED) |
| Needs Ming | Register the landing site as an app row and issue its `releases` credential (like M-2) |
| Attempts | 0 |
| Created | 2026-12-07 |
| Claimed by | — |
| PR | — |

## Goal
A push of `release/vX.Y.Z` in `mmlabs-online/landing` records the release (git sha, image digest, merged
PRs) in the org-admin-api release log, so the site appears on the admin-pan Releases screen.

## Scope reference
- `docs/release-log.md` → "App write", "Building `changes` from merged PRs", "Copy-paste: app release
  workflow step" (ADM-034, ADM-037).
- Work happens in **`mmlabs-online/landing`** (no board of its own); tracked here.
- Reference: the `release-log` job + `.github/scripts/release_log.py` in simap, admin-pan, org-admin-api.

## Scope
- Add a `release-log` job to `landing/.github/workflows/release.yml` (`needs: release`, Environment
  `release`, `continue-on-error: true`), copying `.github/scripts/release_log.py` from another app repo.
- App key: `site` (matches `apps/site/` in the deployment repo) unless Ming picks another.

## Out of scope
- The deploy report in `deploy-site.yml` (ADM-066).

## Acceptance criteria
- [ ] The job sends `PUT /api/v1/apps/<key>/releases/production/vX.Y.Z` with git sha, image digest,
      deployment PR and the PRs merged since the previous tag.
- [ ] Missing `MMLABS_RELEASE_CREDENTIAL` → `::notice::`; any failure → `::warning::`; the release never fails.
- [ ] The credential reaches curl only through a 0600 header file; only the HTTP status is printed.
- [ ] Next landing release logs `recorded (HTTP 201)` and shows on the admin-pan Releases screen.

## Technical notes
- Files (landing repo): `.github/workflows/release.yml`, `.github/scripts/release_log.py`.

## Test plan
- Unit: none (script is copied as-is from a tested repo).
- Manual: next `release/vX.Y.Z` push; read the job log.

## Notes / answers from Ming

## Handoff
- 2026-12-07 — claude — BACKLOG; created from the release-log audit (landing has no release-log job).
