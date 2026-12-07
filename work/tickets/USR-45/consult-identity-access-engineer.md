## Findings

1. **The current dependency cannot serve a route without `{key}`.** `RequireAppCredential.__call__` takes `key: str` (`app/modules/app_credentials/deps.py:51`) and passes it as `path_key` to `authenticate` (`deps.py:60-67`). `authenticate` then checks `app.key != path_key` (`service.py:187`). The route `POST /api/v1/app-credentials/introspect` has no `{key}` in its path, so FastAPI would read `key` as a required query parameter. That is a silent contract bug: `?key=mail-service` would become part of the auth decision.

2. **The introspect route cannot go on the existing credentials router.** That router has `dependencies=[Depends(current_admin)]` (`router.py:23`). `BearerRouteMatcher` classifies any route with `current_admin` in its dependencies as Bearer (`app/modules/admin_auth/route_classes.py:26-27`), which would turn on admin CORS and break the class-4 tests. The route needs its own router, registered in `app/api/router.py` as the other app routers are (`router.py:34-38`).

3. **Issuance rules need three changes in `service.py:122-129`:**
   - Today `admin` may hold `releases` only (`service.py:123-124`).
   - Nothing limits a scope to one app.
   - `limits:write` is refused at `service.py:127-128` and must stay so.

   The existing refusal codes are `admin_app`, `app_disabled`, `scope_not_available` and `credential_limit`. None of them fits "this scope is reserved for another app" (ticket line 58 says "the existing refusal error").

4. **Runtime scopes and the lock.** `RUNTIME_SCOPES` (`models.py:30-38`) decides lock behaviour. `RequireAppCredential` raises `ValueError` if a runtime scope is used with `lock=True` (`deps.py:40-42`). `credentials:introspect` is a hot runtime path, so it belongs in `RUNTIME_SCOPES` and gets the throttled touch (`service.py:196-202`). `mail:send` is never authenticated on a route, but it is still a runtime key by ADR-0022 §2.

5. **`authenticate` must not be reused for the target token.** It raises errors, logs the reason and writes denied audit rows (`service.py:169-195`). Introspection needs a separate pure path that returns a result: `parse_credential` (`codec.py`) → `get_with_app` (`repository.py:67-75`) → `hmac.compare_digest` → revoked, app status and scope checks. A deployer key (`mmdk_`) or a JWT fails `parse_credential` (`codec.py:241`) and so becomes `active: false` without extra code.

6. **Rate-limit building blocks exist.** They are the per-IP `rate_limit(scope)` route dependency (`app/core/rate_limit.py:148-163`), `enforce_subject_limit` per key (`rate_limit.py:166-184`) and `enforce_failure_limit` (`rate_limit.py:187-205`). All three `Literal` lists and `_LIMITS` need new entries, plus config keys in `app/core/config.py` and `.env.example`; both are High paths. The usage router shows the pattern: `rate_limit("usage")` → credential dependency → `enforce_subject_limit(..., caller.key_id)` (`app/modules/usage/app_router.py:68-90`).

7. **USR-41 is not merged** (ticket state BACKLOG). It puts a non-counting failure-bucket check inside `RequireAppCredential.__call__` (USR-41 ticket, Scope). Today the failure bucket is only counted after a failed caller authentication (`deps.py:68-71`).

8. **Registry test constraints** (`tests/test_route_auth_classes.py`):
   - `test_app_credential_allow_list_is_exact` (`:315-338`) finds routes by `isinstance(call, RequireAppCredential)`.
   - `test_openapi_bearer_scheme` (`:376-379`) requires `security == [{"appCredential": []}]` and responses 401 and 403.
   - The parametrised CORS, 401 and admin-JWT tests (`:507-547`, `:623`) run over `APP_CREDENTIAL_ROUTES` automatically.

   A subclass of `RequireAppCredential` that reuses `app_credential_scheme` (`deps.py:23-25`) passes all of these.

9. **Validation errors never echo input** (`app/core/errors.py:224`), and the uvicorn access log strips query strings (`app/core/access_log.py`). A token in the JSON body therefore does not leak through 422 responses or access logs.

10. **Downgrade precedent.** ADM-042's downgrade deletes the rows of its new scopes before recreating the CHECK (`migrations/versions/20261122_c91e4b7a3d58_adm042_usage_counters_events.py:157-163`). The CHECK text in `models.py:48-51` must match the migration exactly, because Alembic does not compare CHECKs (`models.py:3-4`).

11. **R9 is not in the ticket's file list.** `POST /api/v1/app-credentials/introspect` answers 200, not 201, and is a verb route. That needs an R9 exception in `CLAUDE.md` (precedent: D36 usage verb routes, D43 `users/search`).

12. **ADR-0005 conflict.** ADR-0005 states "no introspection" (`docs/adr/0005-access-token-signing.md:77`). That statement is about JWTs, but the new ADR should say explicitly that the two do not conflict, so a reader does not take this as a JWT revocation path.

13. **mail-service outage rule leaves revocation unbounded.** mail-service §6.3 says "If org-admin-api is down, cached keys keep working" (`/home/user/mail-service/docs/spec-v1.md:213-214`) and sets no upper bound on how long. Combined with a per-key limit on mail-service's single introspection key, this matters (Risks 1).

## Recommendations

1. **Dependency** (acceptance criteria 3, R3):
   - Factor the body of `RequireAppCredential.__call__` into a shared method that takes `path_key`.
   - Add a subclass, e.g. `RequireIntrospectionCredential(RequireAppCredential)`, whose `__call__` has no `key` parameter and passes the constant `MAIL_SERVICE_APP_KEY = "mail-service"`. Build it with `scope=CREDENTIALS_INTROSPECT`, `lock=False`, `failed_auth_scope="introspect_auth_failed"`.
   - The registry test then still finds it, and when USR-41 lands its pre-check covers this route too, without touching it again.
   - The fixed app key is a second check on top of the issuance restriction: another app's key gets 403 `app_credential_mismatch`, audited `denied`.

2. **Router:** a new `app/modules/app_credentials/introspect_router.py` with `prefix="/app-credentials"` and no `current_admin`. Dependency order: `rate_limit("credential_introspect")` (per IP) → caller dependency → `enforce_subject_limit(request, "introspect_key", caller.key_id)` → service. Set `Cache-Control: no-store` on every response, including `active: false` (acceptance criteria 4).

3. **Service:** a new `AppCredentialService.introspect(raw: str) -> IntrospectionResult`. It returns `active=True, app_key, scope` only if all of these hold: the format parses, the row is found, the digest matches, `revoked_at IS NULL`, `app.status == active` and `scope == mail:send`. Otherwise it returns one result object. It must not raise, audit or log the token. Log one line, `credential_introspected caller=<key_id> target=<key_id|-> active=<bool> reason=<…>`; key ids are public (ADR-0016 §3). The reason belongs in server logs only (role rule 8; acceptance criteria 2).

4. **Target `last_used_at`:** do a throttled touch of the target `mail:send` key on `active: true`, using `touch_last_used_throttled` (`repository.py:88-107`). Otherwise staff see `last_used_at = null` forever on every `mail:send` key and lose the "unused key" signal during revocation reviews.

5. **Schema** (`schemas.py`): `IntrospectRequest(token: str = Field(max_length=256))` with `extra="forbid"`. Response models: `{active: true, app_key, scope}` and `{active: false}`. Exclude null fields so the inactive body is byte-identical for every reason. Assert byte equality in tests (acceptance criteria 2).

6. **Issuance** (`service.py:122-129`), in this order:
   - `admin` allow-list becomes `{RELEASES, MAIL_SEND}`.
   - `CREDENTIALS_INTROSPECT` is allowed only when `app.key == MAIL_SERVICE_APP_KEY`; otherwise 409 `conflict` with detail reason `scope_reserved` (see Open question 1).
   - `LIMITS_WRITE` stays refused.

   Keep `MAX_ACTIVE` per (app, scope) at 2, for rotation. Update the 409 description on `router.py:292` (acceptance criteria 1).

7. **Caller-auth failures:** count them in a new failure bucket, `introspect_auth_failed`. An `active: false` result is a successful call and must not count, as the ticket says. Test that 50 calls returning `active: false` within the window never return 429 from the failure bucket, only from the per-key bucket at its own limit.

8. **Audit** (acceptance criteria 4, R4): agree with no row per successful introspection. It is a read with no change and is cached for 60 s; precedent is ADR-0022 §9, where consume is not audited. Add a new `AuditAction.APP_CREDENTIAL_INTROSPECTED = "app_credential.introspected"`, used only for denied rows (mismatch, scope). The action format CHECK needs no migration. Assert in a test that the target token is absent from every audit row and log record. Use a fake `mmak_` value and `caplog`.

9. **Migration** (acceptance criteria 5, R2): recreate `ck_app_credentials_scope_valid` with `'mail:send', 'credentials:introspect'`. `downgrade()` deletes rows with those scopes before recreating the old CHECK, following the ADM-042 precedent. Deleting a key is the safe direction because it acts as a revocation. State this in the ADR. Update the CHECK text in `models.py:48-51` in the same commit.

10. **Docs** (acceptance criteria 6):
    - The new ADR amends ADR-0021 §1/§11 and ADR-0022 §1 (`admin` may hold `mail:send`).
    - It names `mail-service` as the only holder of `credentials:introspect`, says the body is shaped like RFC 7662 but is JSON (not form-encoded) and not RFC 7662-compliant, and records the ADR-0005 distinction.
    - The R3 class-4 text gains both scopes.
    - Add the R9 exception.
    - `docs/consumers.md` states the consumer rules in Recommendation 11.

11. **Contract for `docs/consumers.md`** (mail-service obligations; raise as a mail-service follow-up, not code here):
    - Check the `mmak_` regex locally before introspecting.
    - Cache `active: true` for 60 s or less.
    - Cache `active: false` briefly (about 10 s) by SHA-256 of the token.
    - Apply its own per-IP limit before introspecting.
    - Treat 429 or 5xx from introspection as "unavailable". Let a stale positive cache entry keep working for at most a bounded time (proposed 15 min), never without limit.

12. **Tests beyond the acceptance criteria:**
    - `?key=` on the query string has no effect.
    - A `mail:send` key used as the caller → 403 `app_credential_mismatch`, or `app_credential_scope` when it is mail-service's own.
    - The mail-service credential introspected as the token → `active: false`.
    - Disabling the target's app flips the next call to `active: false`.
    - A `mail:send` key on every `APP_CREDENTIAL` route → 403 scope, and on every Bearer route → 401 (the existing parametrised tests cover this once a fixture issues a `mail:send` key).

## Risks

1. **Denial of service through a shared per-key bucket, which also defeats revocation (High).** mail-service is public. An attacker sends random well-formed `mmak_` tokens. Without negative caching, each one becomes an introspection call, and they all draw on the one `credentials:introspect` key's per-key bucket. Once it is exhausted, every legitimate first-seen key gets `503 auth_unavailable`. If mail-service treats 429 as "down" and serves stale cache without a bound (`spec-v1.md:213`), a revoked key keeps working for as long as the flood lasts. The fix is mainly on the mail-service side (Recommendation 11). On this side, size the per-key limit generously (proposed 600/60 s) and document it.

2. **Oracle (accepted, bounded).** A leaked `credentials:introspect` key lets its holder test guessed `mail:send` secrets. The 256-bit secret makes guessing infeasible; the real exposure is confirming a `mail:send` key leaked elsewhere. Containment:
   - The key is limited to the `mail-service` app.
   - Revocation is immediate.
   - There is a per-key limit.
   - `active: false` never says why.

   No timing side channel worth closing: the `key_id` is public, and the secret is compared with `compare_digest`.

3. **Revocation delay.** A revoked or disabled-app `mail:send` key still sends mail for up to 60 s through mail-service's cache. mail-service accepts this (`spec-v1.md:213`). State it in the ADR as an accepted risk, the same way ADR-0022 §3 does.

4. **Hard-coded app key `mail-service`.** Whoever registers an app with that key gets the introspect privilege. Only staff can create apps and app keys are immutable, so this is low risk. The ADR should name the key, and `ming-todo` should register it before any other use of the name.

5. **Side effects of registering `mail-service` as an app.** It becomes an ordinary app row, which normally means users could join it and mint `aud=mail-service` tokens. Check at PLAN that an app with no roles or origins exposes nothing useful. If it does, record the gap as a follow-up; do not fix it in this ticket (R7).

6. **Merge order with USR-41.** If USR-45 merges first with its own `__call__` override (rather than the shared method in Recommendation 1), USR-41's pre-check will miss the introspect route.

7. **Downgrade deletes keys** of the new scopes. After a rollback, re-issuing keys is a manual step for Ming. Document it in `docs/deploy.md` or in the ADR.

## Open questions

1. **Refusal code for `credentials:introspect` on an app other than `mail-service`.** None of the existing reasons fits. Default: the same 409 `conflict` shape with a new detail reason, `scope_reserved`. The ticket's "existing refusal error" is then read as "the existing 409 error shape", which is additive and touches no other client.

2. **Default values for the three rate limits.** Default:
   - per IP before auth: 600/60 s
   - per key after auth: 600/60 s
   - failed auth per IP: 20/60 s

   All in config. mail-service hits this only on cache misses, so the per-key limit can be high. Ming may tune them in deploy env.

3. **Touch `last_used_at` of the target `mail:send` key on `active: true`?** Default: yes, throttled at 60 s (Recommendation 4).

4. **Return `key_id` in the `active: true` body**, so mail-service can log and alert on which key an app used? Default: no, keep the ticket's three fields. mail-service can derive `key_id` from the token itself, because the format is public.

5. **Should `docs/consumers.md` impose the bounded stale-on-error rule (15 min) and the negative cache on mail-service**, and should a cross-repo follow-up be opened in mail-service? Default: yes. Write it into the contract, and open a `debt` issue for mail-service MAIL-006. Without it, Risk 1 makes revocation depend on org-admin-api being reachable.

6. **Can `admin`'s `mail:send` key share the deploy environment with its `releases` key?** Default: no. Keep the ADR-0022 §2 rule: a runtime key lives only in the runtime deploy environment, never in CI. The ADR should state that `MAIL_SERVICE_CREDENTIAL` for org-admin-api is a runtime secret, set by Ming.
