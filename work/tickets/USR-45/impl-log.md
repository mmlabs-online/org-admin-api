## Attempt 1 — 2026-12-07

Environment: no Docker; local Postgres with databases `org_admin` and `org_admin_test`, user/password `postgres`/`postgres`.
`uv run alembic heads` before generating the migration: `e7b2c4f9a316 (head)`; new revision `f3a91c5d8e27`.
Migrations ran only against the local `org_admin` / `org_admin_test` databases.

### Files touched
| File | Required because |
|---|---|
| `app/modules/app_credentials/models.py` | Two enum values, `RUNTIME_SCOPES`, CHECK text, `MAIL_SERVICE_APP_KEY` (AC1, AC5) |
| `app/modules/app_credentials/service.py` | Issuance rules, shared `_lookup`, `introspect()` (AC1, AC2) |
| `app/modules/app_credentials/deps.py` | `AppCredentialAuth` base, `RequireServiceCredential`, `IntrospectCredentialDep` (AC3) |
| `app/modules/app_credentials/schemas.py` | `CredentialIntrospect`, `CredentialIntrospection` (AC2) |
| `app/modules/app_credentials/introspect_router.py` (new) | The route, class 4, no `current_admin` (AC2-AC4) |
| `app/modules/app_credentials/router.py` | 409 description lists the new reasons |
| `app/api/router.py` | Mount the route |
| `app/core/rate_limit.py`, `app/core/config.py` | Three buckets, six settings (AC4, R5) |
| `app/modules/audit/actions.py` | `APP_CREDENTIAL_INTROSPECTED` (denied rows) |
| `migrations/versions/20261207_f3a91c5d8e27_usr45_mail_credential_scopes.py` (new) | Widen the CHECK; downgrade deletes new-scope rows (AC5, R2) |
| `tests/test_app_credential_introspect.py` (new), `tests/test_app_credentials_api.py`, `tests/test_app_credential_scope_migration.py`, `tests/test_route_auth_classes.py` | Plan's test list (R8) |
| `docs/adr/0031-mail-service-introspection.md` (new), `docs/consumers.md`, `docs/spec-v1.md`, `CLAUDE.md` | AC6 |

### Tests added / changed
- `tests/test_app_credential_introspect.py`: all tests of the plan's table (active, admin app, 8 inactive cases, caller itself, disable flip, throttled touch, 401/403 cases, `?key=` ignored, 422/413/411/415, per-IP/per-key/failed-auth 429, no-failure-count for inactive, no-store, token never logged/audited/echoed, no success audit row).
- `tests/test_app_credentials_api.py`: `test_issue_mail_send_for_normal_app_201`, `..._for_admin_app_201`, `test_issue_introspect_for_mail_service_201`, `..._for_other_app_409`, `..._for_admin_app_409`, `test_mail_send_credential_limit_per_scope`.
- `tests/test_app_credential_scope_migration.py`: `test_mail_scopes_round_trip`, `test_model_check_matches_db_check`.
- `tests/test_route_auth_classes.py`: `INTROSPECT` registry entry, `AppCredentialAuth` isinstance, `lock is False`, `test_mail_send_scope_accepted_nowhere`, `test_mail_send_key_rejected_on_every_route`.
- `tests/test_audit_coverage.py`: one registry entry (see out-of-plan).

### Checks (actual output summary)
- ruff check / format --check on `app tests migrations`: all passed / 466 files already formatted.
- `uv run mypy app`: Success, no issues found in 221 source files.
- full `uv run pytest -q` (before the audit-coverage registry fix): 1 failed, 4794 passed in 18:11 (`test_audit_coverage.py::test_app_credential_routes_are_classified`, a registry the plan did not list). After adding the entry: `tests/test_audit_coverage.py` 96 passed. Other files unchanged since the full run.
- `uv run alembic upgrade head` then `uv run alembic check`: "No new upgrade operations detected."
- `make check` as a whole is NOT green on this branch: its `lint` step (`ruff check .`) fails with 13 errors, all in `.github/scripts/risk_tier.py` (kit file, not touched here; same 13 errors with my changes stashed). I did not run `make check` end to end for that reason; its parts were run as listed above.

### Out-of-plan files
- `tests/test_audit_coverage.py` — `APP_CREDENTIAL_AUDITED` must list every route in `APP_CREDENTIAL_ROUTES` (`test_app_credential_routes_are_classified`); one entry added.
- `.env.example` — NOT edited: a command that read it was refused by the permission classifier, so I did not retry or work around it. Ming (or the orchestrator) must add these 6 names, no values, next to the `USAGE_*` block:
  `CREDENTIAL_INTROSPECT_RATE_LIMIT`, `CREDENTIAL_INTROSPECT_RATE_WINDOW_SECONDS`, `CREDENTIAL_INTROSPECT_KEY_RATE_LIMIT`, `CREDENTIAL_INTROSPECT_KEY_RATE_WINDOW_SECONDS`, `CREDENTIAL_INTROSPECT_AUTH_FAILED_RATE_LIMIT`, `CREDENTIAL_INTROSPECT_AUTH_FAILED_RATE_WINDOW_SECONDS` (defaults 600/60/600/60/20/60).

### Follow-ups (noticed, not done)
- `.github/scripts/risk_tier.py` fails `ruff check` and `ruff format --check` (13 errors), so `make check` is red on a clean checkout; fix in the spaceM kit.
- Plan follow-ups (a)-(e) (USR-41 note, MAIL-006 debt, admin-pan dropdown, ming-todo, ADM-066) remain for the orchestrator.

### Scope self-check
- Could the diff be smaller? No; every change maps to the plan's file list, plus the one registry entry.
- Diff size: see `git diff --stat f0e5113..HEAD`.
