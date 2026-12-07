# Security review — USR-45 (appsec-engineer)

## Attempt 1

Date: 2026-12-07. Scope: `git diff origin/main...HEAD` at `4711a3b` (branch `ticket/USR-45`). Focus: oracle and leak
behaviour of `POST /api/v1/app-credentials/introspect`, caller auth, issuance rules, rate-limit order, migration
downgrade.

**Verdict: no 🔴. 2 × 🟡, 5 × 💭.** The endpoint does what ADR-0031 says. The only real gap is in a test: the "token is
never logged" assertion passes without checking anything (🟡1).

### What I verified (in a scratch copy, against a separate scratch test DB)
- Targeted tests: `test_app_credential_introspect.py`, `test_app_credential_scope_migration.py`,
  `test_route_auth_classes.py` and `test_app_credentials_api.py` all pass (413 passed). `ruff check app migrations`
  and `mypy app` are clean. `alembic heads` shows one head, `f3a91c5d8e27`. `alembic check` is clean.
  `downgrade e7b2c4f9a316` followed by `upgrade head` runs without errors. `origin/main` has no new commits since the merge.
- **Inactive bodies are identical.** `introspect()` (`service.py:201-226`) never raises, audits or calls `_reject` for the
  subject token. Every failure goes through one `return None`, and the router builds `CredentialIntrospection(active=False)`
  with `response_model_exclude_none`. My probes returned exactly `{"active":false}` for:
  - a valid key with a trailing space or a trailing `\n` (`\Z` in `codec._RE`, not `$`);
  - an upper-cased valid key;
  - the caller's own key.
  The existing parametrized test covers unknown, malformed, wrong secret, revoked, other scope, disabled app and
  deployer key.
- **Shared lookup.** `_lookup` is shared by `authenticate` and `introspect`, so the two paths cannot drift apart. It
  compares in constant time with `hmac.compare_digest`. `parse_credential` caps the length at 128 before the regex runs,
  so a lone surrogate or other junk never reaches `secret_hash`, and an odd body cannot cause a 500.
- **Caller auth.** `RequireServiceCredential.__call__` has no `key` parameter, so the route has no query parameter in
  OpenAPI (`parameters: None`). `?key=simap&app_key=simap` has no effect: a simap key still gets 403
  `app_credential_mismatch`, and a real `credentials:introspect` key with the same query still works normally. The app
  is fixed by the constant `MAIL_SERVICE_APP_KEY` and goes through the existing mismatch check. An admin JWT, a deployer
  key or no auth gets 401 with `WWW-Authenticate: Bearer realm="app"`.
- **Issuance.** The allow-list form is kept: `admin` may hold {`releases`, `mail:send`} only, and that check runs first.
  `credentials:introspect` goes to `mail-service` only (`scope_not_allowed_for_app`). The disabled-app and
  `limits:write` refusals are unchanged. Issuance still needs `admin:*`.
- **Rate-limit order.** The checks run in this order:
  1. `rate_limit("credential_introspect")`, a route-level dependency, per IP (tested without auth: 429);
  2. caller auth, with failures counted in `credential_introspect_auth_failed`;
  3. `enforce_subject_limit(... caller.key_id)`;
  4. only after that, `read_json_body` (1 KiB cap, 5 s timeout).
  `active:false` never counts as an auth failure (tested).
- **No token in responses, audit rows or logs.** The 422 handler drops `input` and `ctx`, and `read_json_body` uses
  `include_input=False`. Probes:
  - an invalid-JSON body that contains the secret → only `json_invalid` with a line and column;
  - a non-string `token` → no value echoed.
  The audit row on denied caller calls has `changes={"reason": …}` only. The new log line formats only key ids. I
  confirmed this with the loggers re-enabled (see 🟡1):
  `app_credential_introspected caller=<key_id> target=<key_id> active=…`; the secret does not appear.
- **Migration.** The CHECK text is identical in the model and in the migration. `downgrade()` deletes the new-scope rows
  before restoring the 6-value CHECK, the same pattern as USR-29. No foreign key references `app_credentials.id`, so the
  `DELETE` cannot fail. Data loss on downgrade is stated in the docstring and in ADR-0031 §7.

### Findings

**🟡1 — The "token never logged" assertion checks nothing (AC4 is not actually verified).**
`tests/test_app_credential_introspect.py:325-340` (`test_token_never_logged_audited_or_echoed`).
- During the test session the logger `app.modules.app_credentials.service` has `disabled = True`, so `caplog` records
  nothing from it. The cause: `migrations/env.py:13` calls `fileConfig(...)` with the default
  `disable_existing_loggers=True` when the test DB is migrated.
- I checked: under `caplog.at_level(DEBUG)`, two introspection calls produced `caplog.records == []`.
- So `assert secret not in caplog.text` would also pass if the service logged the raw token. The code is correct today
  (verified by hand with the loggers re-enabled), but the regression guard the AC asks for does not exist.
- **Fix (test only, Low path):** in this test, re-enable the loggers that matter and add a positive control, so that it
  can no longer pass vacuously:
  ```python
  for name in ("app.modules.app_credentials.service", "uvicorn.access"):  # ACCESS_LOGGER
      monkeypatch.setattr(logging.getLogger(name), "disabled", False)
  ...
  assert "app_credential_introspected" in caplog.text  # proves the logger is live
  assert secret not in caplog.text
  ```
  Also send the secret under a *known* `key_id` (`mmak_<real key_id>_<secret>`), so that the `target=` and
  `reason=secret` paths run.
- **Follow-up (debt, High path, out of scope):** `fileConfig(config.config_file_name, disable_existing_loggers=False)`
  in `migrations/env.py`. Every caplog-based "never logged" test in the suite likely has the same blind spot.

**🟡2 — `.env.example` lacks the 6 new settings (R5).** `app/core/config.py:157-164` adds
`CREDENTIAL_INTROSPECT_{RATE_LIMIT,RATE_WINDOW_SECONDS,KEY_RATE_LIMIT,KEY_RATE_WINDOW_SECONDS,AUTH_FAILED_RATE_LIMIT,AUTH_FAILED_RATE_WINDOW_SECONDS}`,
but `.env.example` is not in the diff (the implementer was refused access; impl-log).
- **Fix:** Ming or the orchestrator adds the 6 names, without values, next to `USAGE_*` before merge. It is a human
  step for agents, because the file is deny-listed.
- The defaults are safe, so this is not a security gap, but R5 requires it.

**💭3 — The failed-auth bucket is enforced only after the failure (USR-41's gap, now on two classes).** `deps.py:66-75`
- Once a client IP is over the 20/60 s failure limit, each further bad request still runs the DB lookup. A valid key of
  another app or scope also still writes a `denied` audit row (`service.py:_denied`) before the 429 replaces the error.
- The real bound is therefore the per-IP 600/60 s limit, not 20.
- This is the same as the usage routes, and plan D-1 defers it to USR-41 on purpose. Make sure follow-up (a) is filed:
  **USR-41 must put its non-counting pre-check in `AppCredentialAuth._authenticate`**, so that `RequireAppCredential`
  and `RequireServiceCredential` both get it.

**💭4 — A caller-header validity oracle for `mail:send` keys (pre-existing class-4 behaviour, F9).**
- Anyone can send a candidate `mail:send` key as the *caller* of introspect and get 403 `app_credential_mismatch` (valid)
  instead of 401 (invalid), without holding the introspect key. Probe confirmed.
- Each such call also writes a `denied` audit row against the target app.
- Low value: the attacker needs the 256-bit secret, and could test it just as well through mail-service. It is limited by
  the failure bucket (with the gap in 💭3).
- No action needed. Optionally name it in ADR-0031 §7 next to the oracle risk.

**💭5 — A 422 `extra_forbidden` echoes the field *name*.**
- Probe: `{"mmak_<id>_<secret>": 1}` → `details[].loc == ["body", "mmak_<id>_<secret>"]`.
- Only the caller that sent it gets it back, but mail-service may log error bodies (the contract tells it to keep its
  own key out of logs, not subject tokens).
- Optional hardening in the shared `read_json_body` or `_validation_error_handler` (follow-up, not this diff): replace
  the loc of an `extra_forbidden` error with a fixed `"<extra>"`.

**💭6 — The DoS coupling depends on mail-service.**
- The negative cache keyed by token hash, and the local format check, do not stop a spray of *unique* well-formed
  random tokens.
- From distributed IPs, such a spray can use up the 600/60 s per-key bucket. Legitimate cache misses then get 503
  `auth_unavailable`, while cached keys keep working thanks to the bounded stale-on-error.
- This is accepted in ADR-0031 §7. For the MAIL-006 debt issue, suggest that mail-service also budget its introspection
  calls, keeping a reserved share for keys it has seen active before, so a spray cannot starve known callers.

**💭7 — Rollback order and the R3 wording.**
- (a) `AppCredentialOut.scope` is typed `AppCredentialScope` (`schemas.py:17`). If the image is rolled back *before* the
  migration downgrade, the old image answers 500 on `GET /apps/{key}/credentials` for any app that holds a
  `mail:send` or `credentials:introspect` row, until `downgrade()` deletes those rows. Add one line to the
  docstring or ADR-0031 §8: "rollback: run the downgrade (it revokes these keys) together with the image rollback".
- (b) `CLAUDE.md` R3 still says `releases` is "the only scope that may be issued for the `admin` app", and later in the
  same rule that `mail:send` is issuable for `admin`. Change it to "(with `mail:send`, the only scopes …)".

### Follow-ups (out of scope)
- `migrations/env.py`: `disable_existing_loggers=False` (see 🟡1), then re-check the other caplog-based leak tests.
- USR-41 pre-check in `AppCredentialAuth._authenticate` (💭3; the plan's follow-up (a)).
- Shared 422 handler: do not echo extra field names (💭5).
- MAIL-006 debt: a budget that favours known keys during a spray (💭6), on top of the contract items already listed.
