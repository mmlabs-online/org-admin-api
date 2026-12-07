## Findings

Severity uses the role file's scale (`.claude/agents/security-architect.md:80-85`). Line numbers refer to the current `main` checkout (`07e4591`).

**F1 (High, design blocker): `RequireAppCredential` cannot be reused as-is for the introspection route.**
- `RequireAppCredential.__call__` declares `key: str` (`app/modules/app_credentials/deps.py:51`). `AppCredentialService.authenticate` matches it against the credential's app (`service.py:187-190`).
- `POST /api/v1/app-credentials/introspect` has no `{key}` path segment. FastAPI would therefore read `key` from the query string. The result is a 422 before auth, or worse, a caller-controlled `?key=mail-service` that decides the app match.
- The registry test collects only `RequireAppCredential` instances (`tests/test_route_auth_classes.py:315-339`). A new dependency class would sit outside that check unless the test is extended.

**F2 (High): there are two credentials in one request, and only one of them may go through `authenticate()`.**
- The caller key arrives in `Authorization`. The subject token arrives in the body.
- `authenticate()` has side effects that must not apply to the subject token:
  - it logs a deny reason with the `key_id` (`service.py:40-43, 184, 188, 193`);
  - it writes `denied` audit rows against the subject's app (`service.py:189, 194, 207-217`);
  - it raises 401/403 (`service.py:169-195`);
  - it touches `last_used_at` (`service.py:196-202`).
- Running the subject token through it would turn `active:false` into caller errors. It would also write audit rows an attacker controls, and give away the reason the ticket says must stay hidden (`work/tickets/USR-45/ticket.md:39-41`).
- The subject check therefore needs its own read-only service method. It can reuse `parse_credential` and `secret_hash` (`codec.py:21-31`), `repo.get_with_app` (`repository.py:67-75`) and `hmac.compare_digest`.

**F3 (High): DoS amplification through the public mail-service.**
- mail-service is public (`/home/user/mail-service/docs/spec-v1.md:66`, R4). Each request with a token not in its cache triggers one introspection call (`spec-v1.md:207-216`). The spec defines no negative cache.
- An attacker sending random `mmak_…` tokens to mail-service turns each one into an org-admin-api call made with mail-service's own key.
- The ticket asks for a per-key limit after auth (`ticket.md:42`). With the spray above, that bucket fills up, real cache misses get 429, and mail-service answers `503 auth_unavailable` for legitimate callers.
- Rate-limit state is in-process (`app/core/rate_limit.py:1, 29-60`). The Dockerfile runs a single uvicorn process (`Dockerfile:18`), so the setting is the effective limit.

**F4 (Medium): USR-41 interaction.**
- USR-41 is not done yet (`work/backlog.md:105`). It adds a non-counting failure-bucket check before `authenticate`, but only inside `RequireAppCredential.__call__` (`work/tickets/USR-41/ticket.md`).
- Today the failure bucket is only counted after a failure (`deps.py:68-71`), and only for the usage routes (`rate_limit.py:187-205`).
- A new dependency class (F1) would miss USR-41's fix unless one of the two tickets explicitly covers it.
- The ticket already says `active:false` must not count as a caller auth failure (`ticket.md:75-76`). If it did, the spray in F3 would lock mail-service out through the per-IP failure bucket.

**F5 (Medium): the `admin` app rule is coded as an allow-list of one scope.**
- `service.py:122-124` refuses any scope other than `releases` for `admin`. Adding `mail:send` must keep the allow-list form.
- Nothing in issuance restricts a scope to one named app today. `credentials:introspect` → `mail-service` only is a new kind of rule (`ticket.md:35-36`).
- `APP_KEY_RE` accepts `mail-service` (`app/modules/rbac/models.py:33`).
- Issuance needs `admin:*` (`service.py:116`, `require_super`). Registering an app needs only `admin:apps:write`. So an app called `mail-service` can be created by less-privileged staff, but no key can be issued for it without `admin:*`.

**F6 (Medium): registering `mail-service` as an app gives it end-user surface by default.**
- `join_policy` defaults to `open` (`app/modules/rbac/models.py:120-124`).
- The public role catalog `GET /api/v1/apps/{key}/roles` also covers every active app.
- Cookie routes need an `Origin` registered for the `X-MM-App` app (`app/modules/auth/deps.py:65-76`). So an app with no origins cannot be joined from a browser, and an empty `origins` list is the real guard.

**F7 (Low): what already protects the token.**
- Validation errors never echo input (`app/core/errors.py:216-224`).
- The access log drops query strings, and body tokens never appear in it (`app/core/access_log.py`).
- `CacheControlMiddleware` already defaults to `no-store, no-transform` (`app/core/cache_control.py:11-22`). An explicit `no-store` matches the precedent at `usage/app_router.py:61-62`.
- A capped JSON body reader exists: `read_json_body` (`app/modules/releases/body.py:61`, used at `rbac/router.py:518-523`).
- `parse_credential` caps the length at 128 (`codec.py:12, 23-24`).

**F8 (Low): timing difference.**
- An unknown `key_id` returns before the hash compare. A known `key_id` with a wrong secret, a revoked key, a key of another scope or of a disabled app all take the DB-plus-compare path.
- The only party that can observe this is the holder of the `credentials:introspect` key, and all it learns is whether a `key_id` exists. `key_id` is public by design (`codec.py:3`), and the secret is 256 bits.
- The same property exists in `authenticate()` today.

**F9 (Informational): an existing validity oracle.**
- On every class-4 route, a valid key of the wrong scope gives 403 and a bad key gives 401 (ADR-0021 §1; `service.py:191-195`). A stolen `mail:send` key sent as the caller of introspect gets 403 instead of 401, which confirms it is valid.
- This is not new with USR-45, but the introspect route makes it reachable for a new scope.

**F10 (Informational): migration precedent.**
- The USR-29 migration widens `ck_app_credentials_scope_valid`, and its `downgrade()` deletes keys of the new scope (`migrations/versions/20261121_a4c81e6d27f3_usr29_org_members_read_scope.py:7-11, 24-30`). The same pattern fits here.
- In that pattern, downgrade revokes by deleting rows (data loss). It must be documented, as the ticket says (`ticket.md:45-46`).

## Recommendations

**R1 (AC 3; F1): add a dedicated dependency.**
- Add `RequireServiceCredential(scope=CREDENTIALS_INTROSPECT, denied_action=…, app_key="mail-service")`, or an equivalent class with no `key` parameter. It calls `authenticate(raw, path_key=<fixed "mail-service" constant>, scope=…, lock=False)`.
- This reuses the fixed check order (`service.py:165-205`): a caller key of another app gives 403 `app_credential_mismatch`, a `mail-service` key of another scope gives 403 `app_credential_scope`, both audited `denied`.
- Put the `"mail-service"` constant in one place, next to `ADMIN_APP_KEY`.
- Extend `test_app_credential_allow_list_is_exact` (`tests/test_route_auth_classes.py:315-339`) so it collects both dependency classes. Assert the introspect route maps to `{"credentials:introspect"}` with `lock=False`.
- Add `CREDENTIALS_INTROSPECT` to `RUNTIME_SCOPES` (`models.py:206-214`): no app lock, throttled touch.

**R2 (AC 2; F2): add a separate, side-effect-free `introspect(token)` service method.** For example `AppCredentialService.introspect(token) -> IntrospectionResult | None`.
- Order: `parse_credential` → `get_with_app` → `hmac.compare_digest` → `revoked_at IS NULL` → `app.status == active` → `scope == "mail:send"`.
- The result is active only when every step passes. Every other path returns the same `None`.
- No exceptions, no audit, and no deny-reason log. At most one debug or info line with the subject's `key_id`, and only when it matched a row.
- Never pass the subject token to `authenticate`, `_reject` or `_denied`.
- The router serializes `None` to exactly `{"active": false}`. Use a fixed response model (`active`, optional `app_key`, `scope`) with `response_model_exclude_none` so both bodies are byte-stable. Test that the bodies are equal across the six inactive cases in AC 2.
- Should introspection touch the subject key's `last_used_at`? The proposal is a throttled touch via `touch_last_used_throttled` (`repository.py:88-107`), so staff can still see that a `mail:send` key is in use during rotation. See OQ3.

**R3 (AC 4; F3, F4): rate limits and the order of checks.**
- Add new scopes in `rate_limit.py`, with values in `app/core/config.py` (R5):
  - `rate_limit("app_credential_introspect")`: per IP, before auth, on the route;
  - `enforce_subject_limit(…, "introspect_key", caller.key_id)`: per key, after auth;
  - a failure bucket for caller auth failures only.
- Do USR-41's "check the failure bucket without counting before authenticating" in the new dependency now, so it is not missed. Record in USR-41's Handoff that the introspect dependency already follows the pattern.
- An `active:false` result must never count in any failure bucket. Test this: 200 × N inactive introspections, then a valid one still returns 200.
- Set the pre-auth per-IP limit ≥ the per-key limit, because mail-service is a single IP.

**R4 (contract in `docs/consumers.md`; F3): tell mail-service what it must do.** Raise this as a cross-repo follow-up for MAIL-006 (R7: follow-ups, not part of this diff).
- Check the `mmak_` format locally before calling.
- Negative-cache `active:false` by a SHA-256 of the token for about 60 s.
- Apply its own per-IP failed-auth limit before introspecting.
- Treat 401/403/429/5xx/timeout from introspect as `503 auth_unavailable`, never as `active:false` and never as active.
- Only `200` with `active: true` grants access.
- Document the up-to-60 s revocation delay caused by mail-service's cache.

**R5 (AC 1; F5): issuance rules, as allow-lists.**
- `admin`: scope ∈ {`releases`, `mail:send`}.
- `credentials:introspect`: only when `app.key == MAIL_SERVICE_APP_KEY`. Every other app gets 409 with a new reason `scope_not_allowed_for_app`, or the existing `_refusal` shape if the planner prefers to reuse a reason.
- `mail-service` app: refuse every scope except `credentials:introspect` (least privilege; see OQ2).
- `limits:write` refusal unchanged (`service.py:127-128`).
- Test the full app × scope matrix.

**R6 (AC 2, AC 4; F7): request and response handling.**
- Read the body with `read_json_body`, using a small cap (≤ 1 KiB) and a short read timeout.
- Body model `extra="forbid"` with `token: str`, `max_length` 256 or less.
- Every well-formed string that is not a valid key → `{"active": false}`. A missing or non-string field → 422 (no echo).
- Set `Cache-Control: no-store` explicitly.
- No CORS: the route stays outside `/api/v1/auth/` and has no `current_admin`. It joins `APP_CREDENTIAL_ROUTES`, so `test_app_credential_route_no_cors` covers it. `_fill` needs no change.
- Test that no token value appears in logs (`caplog`), audit rows or bodies, with a fake key.

**R7 (audit, `ticket.md:43-44`): agree with no row per success.**
- Precedent: ADR-0022 §9, which records no audit entry for consume calls.
- Add one new action, e.g. `app_credential.introspected`, used only for `denied` rows: caller mismatch or wrong scope. Actor `app:mail-service/<key_id>`, `changes={"reason": …}`, never the subject token or the subject's `key_id`.

**R8 (ADR and docs).** The new ADR should:
- amend ADR-0021 §11 and ADR-0022 §1 (`admin` may hold `mail:send`) and ADR-0016 §1 (a class-4 route whose app is fixed by the server, not taken from the path);
- state the blast radius (Risks below);
- give the ops checklist for Ming: register `mail-service` with `join_policy=closed`, no origins and no roles (F6); issue the keys through `admin:*`; store the key only in mail-service's deploy env.

Also update the R3 class 4 text in `CLAUDE.md:377` for both scopes, with `mail:send` "accepted on no route".

**R9 (AC 5; F10): migration.** Widen the CHECK on both `models.py:224-228` and the migration, with the texts identical. `downgrade()` deletes `mail:send` and `credentials:introspect` rows first, as in the USR-29 precedent, and says so in its docstring. Round-trip test.

## Risks

- **A leaked `credentials:introspect` key.** Its holder can test stolen `mail:send` keys and learn the app key of each. It cannot enumerate keys (256-bit secret) and cannot send mail. It can also use up mail-service's per-key bucket (auth DoS). Mitigation: immediate revocation, two active keys for rotation, and the key kept only in mail-service's deploy env.
- **A leaked `mail:send` key.** Phishing with official templates through mail-service (mail-service R5). The 60 s cache delays revocation. A leak of the `admin` app's key affects identity mail for every app. Blast radius is limited by mail-service's per-app type allowlist.
- **Auth-DoS through the public mail-service (F3).** If R4 is not done in mail-service, legitimate mail fails with 503 under a cheap random-token flood. The impact is highest for signup and verification mail.
- **Divergence between two authentication paths** (`authenticate` and `introspect`). A future rule change, such as an app-level or expiry check, could reach one path and not the other. Mitigation: share one private helper for the steps "parse → lookup → compare → revoked → app active", and have both paths call it.
- **In-process rate limits** (ADR-0002). Adding uvicorn workers later multiplies every bucket.
- **USR-41 ordering (F4).** Without coordination, one of the two dependency classes keeps the "audit/auth work before the limit" gap.
- **Downgrade deletes keys.** A rollback after go-live silently revokes production mail keys.

## Open questions

1. **Should the response also carry `key_id`?** It would let mail-service log which key sent a mail and rate-limit per key during rotation. `key_id` is public (`codec.py:3`). *Proposed default:* no. Keep `{active, app_key, scope}` as in mail-service §6.3 and add `key_id` later if MAIL-006 asks (adding a field is not a breaking change).
2. **Should the `mail-service` app be limited to `credentials:introspect`?** (R5) *Proposed default:* yes. mail-service never needs another scope; its alerts go through Zalo (mail-service M12).
3. **Should introspection touch the subject key's `last_used_at` (throttled, 60 s)?** *Proposed default:* yes. Staff otherwise cannot see which `mail:send` keys are in use, and with mail-service's 60 s cache the cost is about one write per key per minute.
4. **Rate-limit defaults.** *Proposed default:* per IP before auth 240/60 s; per key after auth 120/60 s; caller-failure bucket 10/60 s. All in config and adjustable.
5. **Should the introspect route be restricted to a network allowlist (CIDR of the Mac runner or docker network) as defence in depth?** *Proposed default:* no for v1. Key plus limits are enough, and an allowlist breaks if mail-service moves hosts. Revisit if mail-service runs outside the runner.
6. **Does USR-45 implement the pre-auth failure-bucket check for its own dependency, or wait for USR-41?** *Proposed default:* USR-45 does it for the new dependency now (R3), and USR-41 stays scoped to `RequireAppCredential`.
7. **Error reason for a refused `credentials:introspect` issuance to another app.** *Proposed default:* 409 with a new reason `scope_not_allowed_for_app`. `admin_app` stays the reason for `admin`.
