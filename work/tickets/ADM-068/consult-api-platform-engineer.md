## Findings (ADM-068 API contract consult)

**Current code**
- `AppCreate` (`app/modules/rbac/schemas.py:51-65`), `AppUpdate` (`:68-102`) and `AppFields`/`AppRead` (`:105-129`) have no `admin_url`. `AppRead` is built `from_attributes`, so adding a nullable column plus `admin_url: str | None` to `AppFields` covers list, get, POST and PATCH responses.
- **Blocker for null-clears:** `AppUpdate._null_only_for_default_role` (`schemas.py:93-102`) rejects an explicit null for every field except the three role ids. `admin_url` must be added to that exemption set, or `PATCH {"admin_url": null}` returns 422. Update the docstring ("Null only for the role ids") too.
- **Null vs absent already works in the service.** `_update` (`service.py:447-454`) iterates `model_fields_set` and compares `getattr(app, field)` with the value. So absent leaves the field alone and null is a change when a URL is stored. A null on an already-null field is a no-op, so no audit entry is written.
- **Normalization must happen before that compare.** `changes[field] = value` stores the raw request value. A re-PATCH of `HTTPS://X.mmlabs.online:443/a` against the stored normalized value would show a false change and a spurious audit entry. Normalize in the schema (field validator) or in the service before the compare.
- **Error shapes.**
  - Pydantic validator and `Field(max_length)` failures go through `_validation_error_handler` (`app/core/errors.py:216-229`). They return code `validation_error` and details `[{type, loc, msg}]`, with no `field`/`reason` pair.
  - The §5.18 and ticket contract is code `unprocessable` with `details: [{"field": "admin_url", "reason": ...}]`. That is what `UnprocessableError` and `_register_refusal` produce (`errors.py:53-61`, `service.py:149-152`).
  - So every semantic check (scheme, userinfo, too long, host, loopback) must live in the service or a helper that raises `UnprocessableError`. Do not put them in a Pydantic validator and do not use `Field(max_length=2048)`. Otherwise `admin_url_too_long` can never be emitted and clients get two different 422 shapes for one field.
  - The schema may keep only a type check (`str | None`). Keep length out of the schema and out of OpenAPI `maxLength`, or accept that the OpenAPI `maxLength` is advisory. Describe the 2048 limit in the field description instead.
- **409 reuse.** `ConflictError` with `details=[{"field","reason"}]` is the established pattern (`org_mode_in_use` at `service.py:558-562`, `origin_taken` at `:155-159`, `app_key_taken` at `errors.py:99-106`). Its code stays `conflict`, which matches OQ97(a).
- **Origins write paths.**
  - PATCH: `service.py:564-570`.
  - POST create: `_create` at `:396-417`.
  - CLI `register`: `:657-860`. It routes through `AppService._update` via `AppUpdate.model_validate(fields)` at `:781`, so a guard placed in `_update` covers `register` for existing apps.
  - CLI `set-admin-origins`: `set_admin_origins` at `:868-925`. It writes `app.origins` directly and does not go through `_update`, so it needs its own guard.
- **`app_env` gap.** `register_app` (`router.py:137-141`) and `svc.create` (`service.py:383`) take no `app_env`. PATCH passes `settings.app_env` (`router.py:180-182`). POST needs the `request: Request` plus `settings` pattern, passed into `create`/`_create`. Do not import settings in the service.
- **Audit.** `diff.APP` (`app/modules/audit/diff.py:13-23`) is the allowlist. Adding `"admin_url"` there gives before/after in `app.updated` and `app.created` for free (`service.py:392`, `:429`). The value can carry a query string and is shown to every `admin:apps:read` holder (OQ99).
- **OpenAPI.** `require_permission(..., errors={...})` on POST and PATCH (`router.py:129-136`, `157-170`) documents the response codes. The 409 and 422 texts there must be extended for `admin_url` reasons. POST currently documents no 422 reasons.

## Recommendations

1. **Schema.**
   - `AppFields.admin_url: str | None = Field(default=None, description=...)`. The description states: https only, host must be one of the app's origins, max 2048 characters, null when unset, loopback http only outside staging and production.
   - `AppCreate.admin_url: str | None = Field(default=None, description=...)`.
   - `AppUpdate.admin_url: str | None = Field(default=None, description="Set, or null to clear; absent leaves it unchanged")`.
   - Add `admin_url` to the null exemption in `_null_only_for_default_role`.
   - Keep `extra="forbid"` as is.
2. **Errors (stable once shipped), all `UnprocessableError`, code `unprocessable`, `details=[{"field": "admin_url", "reason": R}]`:**
   - `admin_url_invalid` (absolute-URL parse failure, wrong scheme, userinfo, non-ASCII, control or whitespace characters, `\`, `%` or `@` in the authority, and empty string per OQ99).
   - `admin_url_too_long`.
   - `admin_url_host_not_in_origins`. Use the origin match per OQ98, so one reason also covers the wrong port.
   - `admin_url_loopback_not_allowed`.
   - `admin_url_origin_in_use` is a `ConflictError` with field `origins` (OQ97a).
   - No `details` value may echo the URL, per the `UnprocessableError` docstring.
   - Do not split `admin_url_invalid` into many reasons. Fewer public reasons are easier to keep stable.
   - If the `admin` app is forbidden, add `admin_app_not_allowed`. That name is already used for `super_admin_role_id` (`router.py:164`), so reuse it with field `admin_url`.
3. **Order of checks** (so the reason is deterministic):
   - Too long, then invalid shape, then loopback, then host against the resulting origins.
   - On PATCH, the "resulting origins" are `data.origins` if present, otherwise `app.origins`. Also cover a PATCH that changes only `origins` and leaves `admin_url` untouched, which runs the OQ97 guard.
   - Skip the OQ97 conflict when the same PATCH sets or clears `admin_url`. Validate the new URL against the new origins instead.
   - Loopback origins are filtered out of usable origins in staging and production, so evaluate the host match against usable origins only.
4. **Compatibility within v1 (R9).** This is additive: a new nullable response field and a new optional request field. No version bump is needed. The one new behaviour that existing clients can hit is the 409 `admin_url_origin_in_use` on origins PATCH. That is only possible once `admin_url` is set, so it cannot affect any existing client. Document it in the `errors=` text.
5. **Admin-pan consumer.** The owner already accepted these shapes in admin-pan Q17-Q21. Tell admin-pan:
   - It must branch on `error.details[].field` and `reason`, not on message text.
   - It must tolerate unknown reasons.
   - `admin_url` can be null or absent in older cached responses.
   - Render the link only for non-null values, with `rel="noopener noreferrer"`.
   - Clear is `{"admin_url": null}`, never `""` (the empty string is a 422).
   - PATCH has no ETag requirement here, consistent with the rest of the app PATCH.
6. **Audit and CLI.**
   - Add `admin_url` to `diff.APP`.
   - The OQ97 guard goes in `_update` (covers API PATCH and CLI `register`) and in `set_admin_origins`, unless OQ101 forbids `admin_url` on the `admin` app. If OQ101 forbids it, `set-admin-origins` needs no guard. That is a reason to prefer the stricter OQ101 option, because it removes one write path and one 409 case from a High-path change. The decision is Ming's.
   - A CLI refusal should surface the same `reason` text.
7. **Tests.**
   - Each reason, with a `details` shape assertion (`field` and `reason` only, no URL echo).
   - Null versus absent versus no-op: no audit row, `updated_at` unchanged.
   - Normalization idempotency (a case-variant re-PATCH is a no-op).
   - Create with and without `admin_url`.
   - Create with an `admin_url` whose host is not in the same request's origins.
   - Loopback in each `app_env`.
   - An origins PATCH that conflicts, passes with a co-set `admin_url`, and passes with a co-cleared one.
   - The CLI `register` path.
   - `/openapi.json` carries `admin_url` on all three schemas.
   - 401/403.
   - G1 on the `admin` app (`require_super` at `service.py:456-457` already covers any change to it).

## Risks
- A Pydantic-level validator or `max_length` would silently produce the `validation_error` shape and break the stable-reason contract.
- Missing the `_null_only_for_default_role` exemption gives a confusing 422 on clear.
- Un-normalized compare causes false audit entries.
- `set_admin_origins` bypasses `_update`, so the OQ97 guard can be bypassed there. This is only relevant if the `admin` app may carry an `admin_url`.
- Concurrency: `_locked_app` locks the app row in `_update`. The new guard runs inside that lock, which is fine. `create` has no such lock, but there is no prior state to protect.
- `admin_url` values containing a query string end up in audit rows and in API responses to every `admin:apps:read` holder (OQ99). Refusing queries is the safer choice, and secrets are not an expected part of an admin URL.
- A loopback `admin_url` is only blocked by explicit logic. A non-admin app can hold a loopback origin in production today (`_validate_admin_origins` applies only to the `admin` app), so do not rely on origin filtering.
- The `app_env` change on POST touches the router signature, so check that any existing tests calling `svc.create` directly are updated.

## Open questions
- OQ97: confirm 409 `admin_url_origin_in_use` (a), with the co-set exception.
- OQ98: origin match (scheme, host and port) or host only. Recommend origin match.
- OQ99: refuse query strings? Recommend yes (a secret could leak into the audit log and API reads). Fragments are allowed for hash-routed SPAs.
- OQ100: confirm staging is treated like production for loopback.
- OQ101: the consult recommended 422 `admin_app_not_allowed`, the spec proposes allowing it. This is Ming's decision, and forbidding it shrinks the High-path surface.
- OQ103: confirm `admin:apps:write` for both POST and PATCH, and that admin-pan's spec §5.4.1 is corrected.
- Whether `too_long` should be checked before `invalid` for a very long malformed string. Recommend length first.

Files read (all absolute): /home/user/org-admin-api/work/tickets/ADM-068/ticket.md, /home/user/org-admin-api/docs/spec-v1.md (451-473, 622-631), /home/user/org-admin-api/app/modules/rbac/schemas.py, /home/user/org-admin-api/app/modules/rbac/service.py, /home/user/org-admin-api/app/modules/rbac/router.py, /home/user/org-admin-api/app/core/errors.py, /home/user/org-admin-api/app/modules/audit/diff.py.
