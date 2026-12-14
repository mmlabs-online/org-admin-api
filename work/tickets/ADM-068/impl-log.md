# Impl log — ADM-068

## Attempt 1
Environment: no Docker; local PostgreSQL 16 running with databases `org_admin` and `org_admin_test` (user postgres, password postgres).

### Files touched
- `app/modules/rbac/admin_url.py` (new): parse/check/origin_of helper. Required by AC3.
- `app/modules/rbac/models.py`: `App.admin_url`. Storage.
- `migrations/versions/20261214_a8c3d5e7f912_adm068_apps_admin_url.py` (new): add/drop column (lossy downgrade). R2.
- `app/modules/rbac/schemas.py`: field on AppCreate/AppUpdate/AppFields, null exemption. AC1, AC2.
- `app/modules/rbac/service.py`: create/_create take `app_env`; validation, normalized no-op compare, admin-app refusal, OQ97 409 guard. AC2-AC6.
- `app/modules/rbac/router.py`: POST passes `app_env`; `errors=` docs.
- `app/modules/audit/diff.py`: `admin_url` in APP allowlist. R4.
- `app/cli.py`: `MSG_ADMIN_URL_IN_USE` + `_REASONS` entry.
- `docs/identity-architecture.md`: data model line.

### Tests added
`tests/test_rbac_admin_url.py` (new, unit); API/service tests appended to `tests/test_rbac_apps_api.py` (plus `APP_READ_KEYS`); two CLI tests in `tests/test_cli_register_app.py`; `test_app_schemas_have_admin_url` in `tests/test_openapi_contract.py`. Extra: `test_admin_app_admin_url_needs_wildcard_first` (G1 before 422).

### Checks
- Full `make check` run: ruff clean, format clean, `4868 passed, 2 failed` (two new admin-app tests used a nonexistent seeded origin of the `admin` app; fixed, re-ran the 4 touched test files: `307 passed`), then ruff/format/`mypy app` (`Success: no issues found in 222 source files`) and the admin_url tests re-run green after the last lint fix.
- `uv run alembic upgrade head` / `downgrade -1` / `upgrade head` OK; `uv run alembic check`: "No new upgrade operations detected."
- Note: `mypy .` (tests included) reports 152 pre-existing errors; `make check` runs `mypy app` only.

### Out-of-plan files
None.

### Follow-ups
- admin-pan cross-repo items listed in plan (rel noopener, branch on reasons, clear with null; drop `admin:apps:create/update` names).

### Scope self-check
Only plan files touched; no refactors.
