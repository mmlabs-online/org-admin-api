# Review — ADM-068

## Attempt 1 — 2026-12-14
Verdict: PASS

### Checks (run by reviewer)
- `make check` — ruff "All checks passed!"; format "528 files already formatted"; `mypy app` "Success: no issues
  found in 222 source files"; pytest "4870 passed, 2 warnings in 1055.40s (0:17:35)"; exit=0. Run on local
  PostgreSQL 16 (no Docker). This is the full run the implementer had not repeated after its last fix: its count
  (4868 passed + 2 failed = 4870) matches.
- `uv run alembic check` — "No new upgrade operations detected." Before that, on `org_admin`:
  `alembic upgrade head` (f3a91c5d8e27 -> a8c3d5e7f912), `downgrade -1`, `upgrade head`, all OK.

### Acceptance criteria
- [x] List and get return `admin_url` (null when unset); the field and its description are in `/openapi.json` —
  evidence: `tests/test_rbac_apps_api.py › test_app_read_has_exact_keys` (`APP_READ_KEYS` now has `admin_url`),
  `› test_create_app_with_admin_url` (GET, list, and null when unset); `tests/test_openapi_contract.py ›
  test_app_schemas_have_admin_url` (AppRead/AppCreate/AppUpdate, nullable, description present, no maxLength). All pass.
- [x] POST accepts an optional valid `admin_url`; PATCH sets it, and `null` clears it — evidence:
  `› test_create_app_with_admin_url` (stores the normalized value), `› test_patch_admin_url_set_and_clear_with_null`,
  `› test_patch_admin_url_against_new_origins_in_same_request`. The router passes `app_env` on POST
  (`app/modules/rbac/router.py:149`), so the service does not import settings.
- [x] Invalid `admin_url` gives 422 in the R6 envelope with `{field: admin_url, reason}` and does not echo the value —
  evidence: unit tests in `tests/test_rbac_admin_url.py` (length checked first, query refused, `?` inside the
  fragment allowed, the full invalid list from the plan, loopback in each environment, `test_error_never_echoes_value`);
  `› test_create_app_admin_url_refused_422` and `› test_patch_admin_url_refused_422` (no row created or changed;
  the message does not contain the host); `› test_admin_url_loopback_env_matrix` (staging/production, create and
  update). I also probed the parser by hand: leading-zero port, `host.evil.com` suffix and empty port are refused;
  `@` and `//` in the path stay on the same origin.
- [x] An origins change that leaves the stored `admin_url` without its origin gives 409 `admin_url_origin_in_use`,
  unless the same PATCH also sets or clears it, on both the API and the CLI — evidence: `service.py:625-641`;
  `› test_patch_origins_removing_admin_url_origin_409` (row unchanged), `› test_patch_origins_with_cleared_admin_url_ok`,
  `› test_patch_origins_with_new_admin_url_ok`, `› test_patch_origins_keeping_admin_url_origin_ok`;
  `tests/test_cli_register_app.py › test_register_refuses_dropping_admin_url_origin` (exit 1, `MSG_ADMIN_URL_IN_USE`,
  nothing changed) and `› test_register_keeps_admin_url_when_origin_kept`. `set-admin-origins` needs no guard
  because the `admin` app can never hold an `admin_url` (C4).
- [x] Changing `admin_url` writes before/after in the app audit entry, in the same transaction, and a no-op writes
  nothing — evidence: `admin_url` added to `diff.APP` (`app/modules/audit/diff.py:20`); `› test_admin_url_audited`
  (created, then set, then cleared); `› test_patch_admin_url_case_variant_is_noop` (no audit row, `updated_at`
  unchanged).
- [x] Permissions unchanged; the `admin` app follows OQ101 (Ming: forbidden) and G1; 401/403 tested — evidence:
  `› test_admin_url_auth_401_403` (401 on POST/PATCH, 403 with `admin:apps:read` only, GET with read returns the
  field); `› test_admin_app_admin_url_refused_422` (`admin_app_not_allowed`, no audit, row unchanged; `null` is a
  200 no-op); `› test_admin_app_admin_url_needs_wildcard_first` (403 `admin_wildcard_required` comes before the 422).
  Refusal at `service.py:505-510`, after `require_super`.
- [x] The migration adds the column with a working `downgrade()`; no drift; `make check` green — evidence:
  `migrations/versions/20261214_a8c3d5e7f912_adm068_apps_admin_url.py` (`String(2048)` nullable, the same type as
  the model; the downgrade docstring says it is lossy); the round trip and `alembic check` above; `make check` exit=0.

Ming verifies after merge (from plan.md; the PR should carry these):
- After deploy, set `admin_url` for one real app from admin-pan (or with a staff `PATCH`) and check that admin-pan
  shows the link.
- Run the production migration as the usual deploy step (`docs/deploy.md`).

### Issues
None.

### Scope
Every product and test file is in the plan's file list. The other files in `git diff origin/main...HEAD` are loop
artifacts committed earlier on this session branch, not implementer changes:
- `docs/spec-v1.md`: the /idea commit aa79a9e, which predates the ticket.
- `work/backlog.md`, `work/ming-todo.md` (M-18), `work/tickets/ADM-068/*`.

### Rules (CLAUDE.md)
No violations found.
- R1: the router stays HTTP only; the rules live in the service and the pure helper.
- R2: one migration with a downgrade; no drift.
- R3: auth classes unchanged.
- R4: audit is written in the same transaction.
- R5: fixed messages, and the URL is never echoed.
- R6: `UnprocessableError` / `ConflictError` envelopes.
- R8: happy path, 404, 409, 422 and 401/403 are covered.
- R9: the change is additive.

### Blockers from review agents
None. `security-review.md` Attempt 1: PASS, no 🔴 and no 🟡; four 🟢 notes (see that file).

### Nits (do not block)
- `test_admin_url_loopback_env_matrix` checks the allowed case only for `_update` in `test`. Plan listed
  `local`/`test` for create as well; the unit test `test_check_loopback_allowed_in_local_and_test` covers the logic.
- The plan's `test_admin_app_admin_url_refused_422` also mentioned asserting the denied-audit row on the 403 path,
  and a `{"admin_url": null}` no-op without `admin:*`. The 403 is tested, but without the audit-row assertion. The
  null no-op is tested with the full-permission client only.
- If a PATCH re-sends the stored `admin_url` unchanged and also drops its origin, the answer is 422
  `admin_url_host_not_in_origins`, not 409. This is consistent with "sets admin_url in the same request" and is
  documented by neither test nor text. Fine as is.

### Follow-ups (out of scope)
- Record Ming's OQ97–OQ103 answers (C3 query refused, C4 `admin` app forbidden, others as proposed) in spec §8 /
  §5.18. The spec on this branch still shows them open and still says "query allowed" and "admin app allowed".
- admin-pan cross-repo items (from the plan): open the link with `rel="noopener noreferrer"`, branch on
  `details[].reason`, clear with `null`; drop the `admin:apps:create` / `admin:apps:update` names in the admin-pan spec.
