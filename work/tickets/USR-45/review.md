## Attempt 1 — 2026-12-07
Verdict: PASS

Reviewed HEAD `4711a3b` (`git diff origin/main...HEAD`), PR #126 (draft). Checks were run in a copy of the checkout, with the
local Postgres test DB.

### Checks (run by reviewer)
- `make check` › lint: `uv run ruff check .` — "All checks passed!"; `uv run ruff format --check .` — "525 files already
  formatted". The impl-log said lint was red on `.github/scripts/risk_tier.py`. Since then main merged `d3eb71d` (that file
  is now excluded from ruff), so lint is green on HEAD. This is not a mismatch with the implementer's run.
- `make check` › typecheck: `uv run mypy app` — "Success: no issues found in 221 source files".
- `make check` › test: I did not re-run the full suite, because another review agent shares the test DB. The implementer's full run
  had 4794 passed and 1 failed (the `test_audit_coverage.py` registry). The only commits after that run are the one-line registry
  entry and the main merge, which changes only `pyproject.toml` (ruff config) and `work/solo-log.md`. I re-ran every affected file:
  - `tests/test_app_credential_introspect.py tests/test_app_credentials_api.py tests/test_app_credential_scope_migration.py
    tests/test_route_auth_classes.py tests/test_audit_coverage.py tests/test_config.py` — 642 passed.
  - `tests/test_app_manifest_api.py tests/test_app_org_members.py tests/test_app_org_invitations.py tests/test_rate_limit.py
    tests/test_openapi_contract.py tests/test_cors.py tests/test_admin_cors.py tests/test_releases_write_api.py` — 537 passed.
    These exercise the `deps.py` refactor, rate limits, OpenAPI and CORS.
  - `tests/test_usage_auth.py tests/test_usage_consume_api.py tests/test_usage_read_api.py tests/test_usage_settle_refund_api.py
    tests/test_releases_deployment_api.py` — 157 passed. These cover the `_lookup` refactor and the failure bucket.
  - CI `check` on `4711a3b` was still `in_progress` when this review was written; `tier` is success. Confirm that `check` is green
    before Ming merges.
- `uv run alembic heads` — `f3a91c5d8e27 (head)`. `alembic upgrade head` then `uv run alembic check` on the test DB — "No new upgrade
  operations detected."

### Acceptance criteria
- [x] AC1: `mail:send` can be issued for a normal app and for `admin`. `credentials:introspect` can only be issued for `mail-service`:
  another app gets `scope_not_allowed_for_app` and `admin` gets `admin_app`. The `limits:write` rules are unchanged. Evidence:
  `service.py:142-150`; `tests/test_app_credentials_api.py` › `test_issue_mail_send_for_normal_app_201`, `…_for_admin_app_201`,
  `test_issue_introspect_for_mail_service_201`, `…_for_other_app_409`, `…_for_admin_app_409`, `test_mail_send_credential_limit_per_scope`,
  plus the existing admin and `limits:write` tests. All passed.
- [x] AC2: the active body is exact, and the `{"active":false}` body is byte-identical for unknown, malformed, wrong-secret, revoked,
  manifest, usage:write, disabled-app and deployer tokens. Evidence: `service.py:181-226` (shared `_lookup`, `introspect`);
  `test_active_mail_send_key`, `test_admin_app_mail_send_key_active`, `test_inactive_tokens_identical_body[8 cases]`,
  `test_introspect_key_itself_inactive`, `test_disable_app_flips_to_inactive`. All passed. `FAKE` is a well-formed `mmak_` value,
  so the "unknown" case really reaches the DB lookup.
- [x] AC3: no auth, an admin JWT or a deployer key gets 401 `Bearer realm="app"`. Another app's key gets 403 mismatch and the wrong
  scope gets 403 scope, both with a denied audit row. A disabled mail-service gets 403 `app_disabled`. `?key=` is ignored. A
  `mail:send` key is accepted nowhere. Evidence: `deps.py:94-107` (`RequireServiceCredential` with fixed `MAIL_SERVICE_APP_KEY`);
  `test_no_auth_401`, `test_admin_jwt_401`, `test_deployer_key_401`, `test_other_app_key_403_mismatch`, `test_mail_service_wrong_scope_403`,
  `test_disabled_mail_service_403`, `test_query_key_param_ignored`; `test_route_auth_classes.py` › `test_app_credential_allow_list_is_exact`
  (now `isinstance(call, AppCredentialAuth)`), `test_mail_send_scope_accepted_nowhere`, `test_mail_send_key_rejected_on_every_route`,
  and the parametrized class-4 CORS/401/OpenAPI tests. All passed.
- [x] AC4: the route has a per-IP limit (route dependency, first), then the failed-auth bucket, then a per-key limit before the body
  read. `Cache-Control: no-store` is set, and the token is never logged, audited or echoed. Evidence: `introspect_router.py:24,54-56`;
  `test_per_ip_429`, `test_per_key_429`, `test_failed_auth_ip_429`, `test_inactive_results_never_count_as_auth_failures`,
  `test_cache_control_no_store`, `test_token_never_logged_audited_or_echoed`, `test_no_audit_row_on_success`. All passed.
- [x] AC5: the migration round-trips, there is a model/DB CHECK drift guard, and `alembic check` is clean. Evidence:
  `migrations/versions/20261207_f3a91c5d8e27_usr45_mail_credential_scopes.py`. The downgrade deletes the new-scope rows and then
  restores the 6-value CHECK (D-2). The new 8-value text is byte-identical to `models.py:54-56`. `test_mail_scopes_round_trip` and
  `test_model_check_matches_db_check` passed.
- [x] AC6: the ADR, R3/R9 text, spec line and consumer contract were added. Evidence: `docs/adr/0031-mail-service-introspection.md`
  (matches the plan outline §1-§8 plus Rejected), `docs/spec-v1.md:99`, `docs/consumers.md:887-916`, `CLAUDE.md` R3/R9. One stale
  clause remains in R3; see Issue 1.
- [x] AC7 (R8): lint and typecheck are green, and the affected tests are green as listed above. CI `check` is pending (see Checks).

### Ming verification after merge
- Register the `mail-service` app in production (`join_policy=closed`, no origins, no roles) and issue its `credentials:introspect`
  key with `admin:*`. Store it only in mail-service's deploy env. Issue `mail:send` keys for simap, calechip and `admin`. Then, from
  mail-service, introspect a real `mail:send` key and expect `active: true`.

### Human step before merge (not a code defect)
- `.env.example` (deny-listed for agents): Ming adds the 6 names without values, next to `USAGE_*`:
  `CREDENTIAL_INTROSPECT_RATE_LIMIT`, `CREDENTIAL_INTROSPECT_RATE_WINDOW_SECONDS`, `CREDENTIAL_INTROSPECT_KEY_RATE_LIMIT`,
  `CREDENTIAL_INTROSPECT_KEY_RATE_WINDOW_SECONDS`, `CREDENTIAL_INTROSPECT_AUTH_FAILED_RATE_LIMIT`,
  `CREDENTIAL_INTROSPECT_AUTH_FAILED_RATE_WINDOW_SECONDS`. Nothing else depends on this file. All 6 settings have defaults
  (`config.py:159-164`), and `env_ignore_empty=True` (`config.py:35`) means empty `KEY=` lines are ignored. The only tests that read
  the file are `tests/test_config.py:406-423`; they check the `KEY=` format and that a copy gives local defaults, and both pass
  either way. No doc or deploy file lists the `USAGE_*` names. Until the names are added, R5's "keys listed in `.env.example`" is
  not met; this is documentation only. The PR is High either way.

### Issues
#### Issue 1 — 🟡 should-fix — docs / rule text (AC6)
- **Where**: `CLAUDE.md:55` (R3 class 4 (a), the `releases` clause)
- **Expected**: R3 says that `admin` may hold `releases` and `mail:send` (ADR-0031 §1 amends ADR-0021 §11 / ADR-0022 §1).
- **Actual**: the `releases` clause still says "(the only scope that may be issued for the `admin` app; `admin` = org-admin-api)",
  while the new `mail:send` clause in the same cell says it is "issuable for any enabled app and for `admin`". The rule the reviewer
  enforces now contradicts itself. The class-4 header's ADR list `(…; ADR-0016, ADR-0021, ADR-0022, ADR-0025)` also omits ADR-0031.
- **Fix instruction**: in `CLAUDE.md` R3, replace "(the only scope that may be issued for the `admin` app; `admin` = org-admin-api)"
  with "(with `mail:send`, the only scopes that may be issued for the `admin` app; `admin` = org-admin-api; ADR-0031)", and add
  `ADR-0031` to the ADR list after `ADR-0025` in "(4) **machine credential** (D25, D30, D31, D34; ADR-0016, …)". This is a docs-only
  change and can be made in the PR before Ming merges.

### Rules (CLAUDE.md)
- R1: OK. The router does HTTP only; `introspect` is in the service and the lookup goes through the repository.
- R2: OK. A reversible migration, with no new model.
- R3: OK. Class 4 (a), registry updated, no CORS. Text: see Issue 1.
- R4: OK. Denied caller calls are audited in the same transaction by the existing `_denied`; there is no success row, per ADR-0031 §5.
- R5: OK in code. `.env.example` is a human step (above).
- R6: OK. Existing envelope.
- R7: OK. The one out-of-plan file, `tests/test_audit_coverage.py`, is justified in the impl-log.
- R8: see Checks.
- R9: OK. Exception added.
- R11: OK. The token is never logged, audited or echoed (test), and the compare is constant-time.

### Blockers from review agents
None (security-review.md attempt 1: no 🔴; 🟡1 log test fixed in the orchestrator commit after review; 🟡2 `.env.example` is Ming's step, M-17).

### Nits (do not block)
- 💭 `service.py:220-225`: the log line omits `reason=` from the plan (step 4: `… active=%s reason=%s`). A key-id-only reason
  (unknown/secret/revoked/scope/disabled) would help forensics on an oracle endpoint without leaking anything to the caller.
- 💭 `introspect_router.py:56`: `Cache-Control: no-store` is set only on the 200 path. Error responses (401/403/422/429) do not
  carry it. They hold no credential data, so this is harmless.
- 💭 `service.py:216-219`: the result of `touch_last_used_throttled` is ignored. A revoke that commits between `_lookup` and the
  touch still answers `active: true` once. This is within ADR-0031 §7's accepted revocation lag (≤ 60 s + one request).
- 💭 `tests/test_route_auth_classes.py` › `test_mail_send_key_rejected_on_every_route` accepts 401 or 403 on the class-4 routes. 403
  is always expected for a valid key; asserting the exact code per route would be tighter.
- 💭 `ticket.md` shows `PR: —` although draft PR #126 exists (orchestrator bookkeeping).

### Follow-ups (out of scope)
- Plan follow-ups (a)-(e) for the orchestrator:
  - (a) USR-41 Handoff: put the failed-auth pre-check in `AppCredentialAuth._authenticate` (`deps.py:54`) so that both class-4
    (a) dependencies get it.
  - (b) A MAIL-006 debt issue for the consumer contract (negative cache, bounded stale-on-error, non-200 → `auth_unavailable`,
    local format check).
  - (c) admin-pan: add the two new scope values to the issuance dropdown.
  - (d) `work/ming-todo.md`: register `mail-service` and issue the keys.
  - (e) ADM-066 note.
