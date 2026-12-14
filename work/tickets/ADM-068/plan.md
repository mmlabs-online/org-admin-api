Status: READY

# Plan — ADM-068: Apps: optional `admin_url` on AppCreate / AppUpdate / AppRead

> **Plan approved by Ming (2026-12-14) with two changes, applied below:** C3 (OQ99) refuse query strings in
> `admin_url`; C4 (OQ101) forbid `admin_url` on the `admin` app (422 `admin_app_not_allowed`), so C5 is moot. C1, C2
> and C6–C9 stay as proposed. Full list: `## Assumptions` → "Gate confirmations" (C1–C9).

## Scope summary
Spec `docs/spec-v1.md` §5.18 (lines 451-472). Quotes:
- "A new optional field `admin_url: string | null` on the app. Returned on `AppRead` (`GET /api/v1/apps`, `GET
  /api/v1/apps/{key}`, and every response that returns `AppRead`); optional on `AppCreate` (absent = `null`); optional
  on `AppUpdate` (`PATCH /api/v1/apps/{key}`), where an explicit `null` clears it (an exception to `AppUpdate`'s 'null
  only for the role ids' rule) and absent leaves it unchanged. Present in `/openapi.json` with a description."
- "**Validation (owner, Q17 = b):** `https` only; the URL's host must be the host of one of the app's own `origins`
  (after the change, when the same request also changes `origins`; on create, the request's `origins`);
  `http://localhost` / `http://127.0.0.1` accepted only outside production; at most 2048 characters. Invalid → 422 …
  `{"field": "admin_url", "reason": <stable reason>}`. Proposed reasons …: `admin_url_invalid` …,
  `admin_url_too_long`, `admin_url_host_not_in_origins`, `admin_url_loopback_not_allowed`."
- "**No reachability check** at write time (owner, Q20)."
- "**Permissions unchanged:** read with `admin:apps:read`; set … `admin:apps:write` … changing it on the `admin` app
  needs `admin:*` like every other change to that app (G1)."
- "**Audit (R4):** a change writes `before`/`after` `admin_url` in the existing `app.updated` / `app.created` audit
  entry (the field joins the app audit allowlist); a no-op PATCH writes nothing, as today."
- "Storage: one nullable column on `apps` (migration, R2); no index."
- "The manifest `PUT /api/v1/apps/{key}/manifest` cannot change `origins` or `admin_url` … out of the picture."
- Out of scope: "reachability or health checks …; more than one admin URL …; deriving the URL from `origins`; exposing
  `admin_url` on public endpoints …; setting it through the manifest or the CLI."

Open questions (spec §8 lines 624-631): **proposed defaults**, except OQ99 and OQ101, which Ming decided otherwise
(ticket notes, 2026-12-14):
- **OQ97 (a):** an origins change (PATCH, CLI `register` / `set-admin-origins`) that would leave the stored
  `admin_url` without its origin → 409 `conflict`, `details: [{"field": "origins", "reason":
  "admin_url_origin_in_use"}]`, "unless the same PATCH also sets or clears `admin_url`"; "the CLI prints the refusal
  and changes nothing".
- **OQ98:** "the `admin_url`'s normalized origin (`scheme://host[:port]`) must equal one of the app's usable origins".
- **OQ99:** spec default "userinfo refused; path and query allowed; fragment allowed; scheme and host lowercased and
  the default port dropped on store, path and query kept byte for byte (no decoding); non-ASCII anywhere refused …;
  an empty string is refused (use `null` to clear)", **except: query strings refused** (Ming, C3) →
  `admin_url_invalid`. A `?` inside the fragment is part of the fragment and stays allowed.
- **OQ100:** "refuse a loopback `admin_url` in staging and production (`admin_url_loopback_not_allowed`), and also
  accept `https://localhost` and `[::1]` elsewhere".
- **OQ101:** **decided by Ming (C4): forbidden.** A non-null `admin_url` on the `admin` app → 422 `unprocessable`,
  `details: [{"field": "admin_url", "reason": "admin_app_not_allowed"}]` (spec default "allowed" not used).
- **OQ102:** "`admin_url` is kept and returned unchanged when an app is disabled" (no code needed).
- **OQ103:** "no new permission; `admin_url` follows `admin:apps:write`".

`work/decisions.md` has nothing on `admin_url` or OQ97–OQ103.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | List and get return `admin_url` (null when unset); the field and its description are in `/openapi.json` | `test_rbac_apps_api.py › test_app_read_has_exact_keys` (updated `APP_READ_KEYS`), `› test_create_app_with_admin_url`; `test_openapi_contract.py › test_app_schemas_have_admin_url` |
| 2 | POST accepts an optional valid `admin_url`; PATCH sets it; `null` clears it | `› test_create_app_with_admin_url`, `› test_patch_admin_url_set_and_clear_with_null`, `› test_patch_admin_url_against_new_origins_in_same_request` |
| 3 | Invalid `admin_url` → 422 in the R6 envelope, `details == [{"field": "admin_url", "reason": R}]`, stable reason | Unit tests in `tests/test_rbac_admin_url.py`; API tests `› test_create_app_admin_url_refused_422` and `› test_patch_admin_url_refused_422` (parametrized per reason, assert the URL is not echoed in message or details); `› test_admin_url_loopback_env_matrix` (staging/production) |
| 4 | An origins change that orphans the stored `admin_url` → 409 `admin_url_origin_in_use` unless the same PATCH sets or clears `admin_url`; same on the CLI | `› test_patch_origins_removing_admin_url_origin_409`, `› test_patch_origins_with_cleared_admin_url_ok`, `› test_patch_origins_with_new_admin_url_ok`; `test_cli_register_app.py › test_register_refuses_dropping_admin_url_origin` (`set-admin-origins` needs no guard: the `admin` app never has an `admin_url`, C4) |
| 5 | `admin_url` before/after in the app audit entry, same transaction; no-op writes nothing | `› test_admin_url_audited`, `› test_patch_admin_url_case_variant_is_noop` |
| 6 | Permissions unchanged (read `admin:apps:read`, write `admin:apps:write`); a non-null `admin_url` on the `admin` app → 422 `admin_app_not_allowed` (OQ101, Ming C4; G1 still applies first); 401/403 tested | `› test_admin_url_auth_401_403`, `› test_admin_app_admin_url_refused_422` |
| 7 | Migration adds the column with a working `downgrade()`; no drift; `make check` green | `uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head` on the local DB; `uv run alembic check`; `make check` |

## Ming verification after merge
- After deploy, set `admin_url` for one real app from admin-pan (or `PATCH` with a staff token) and check that admin-pan
  shows the link (cross-repo, admin-pan spec §5.4.1).
- Run the production migration as the usual deploy step (`docs/deploy.md`); agents never run it.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/modules/rbac/admin_url.py` (new) | Pure helper: `MAX_ADMIN_URL_LENGTH = 2048`, reason constants, `AdminUrlError(reason)`, `AdminUrl(value, origin)` dataclass, `parse_admin_url(value) -> AdminUrl`, `check_admin_url(url, origins, app_env) -> None`, `origin_of(stored) -> str` | AC3; parsing and validation in a plain module with unit tests (planner rule 6); security consult R-A | Yes (`app/modules/rbac/**`) |
| `app/modules/rbac/models.py` | `App.admin_url: Mapped[str \| None] = mapped_column(String(2048))` after `super_admin_role_id` (line 139), with a one-line comment | Storage (§5.18) | Yes |
| `migrations/versions/20261214_<rev>_adm068_apps_admin_url.py` (new) | Add or drop the column | R2 | Yes (`migrations/**`) |
| `app/modules/rbac/schemas.py` | `admin_url` on `AppCreate` (51-65), `AppUpdate` (68-102) and `AppFields` (105-119); null exemption in `_null_only_for_default_role` (93-102) and its docstring/class docstring | AC1, AC2 | Yes |
| `app/modules/rbac/service.py` | `create`/`_create` take `app_env`; parse and check `admin_url` in `_create` (396-417) and `_update` (441-583); normalized compare; OQ97 guard in `_update`; `admin` app refusal (C4) in `_update` after the G1 check (456-457); `register` passes `app_env` to `_create` (763). `set_admin_origins` (868-905) is not touched | AC2-AC6 | Yes |
| `app/modules/rbac/router.py` | POST `/apps` (125-141) gets `request: Request` and passes `app_env=settings.app_env`; extend the `errors=` docs on POST and PATCH (129-135, 157-167) | AC1, AC3, AC4; ticket note "pass it from the router" | Yes |
| `app/modules/audit/diff.py` | Append `"admin_url"` to `APP` (13-23), after `"origins"` | AC5, R4 | No |
| `app/cli.py` | New `MSG_ADMIN_URL_IN_USE`; map `admin_url_origin_in_use` in `_REASONS` (514-528) only (`_ADMIN_ORIGIN_REASONS` unchanged, C4) | AC4. Without it the refusal prints the misleading `MSG_CONFLICT` "changed concurrently … run again" (`cli.py:634-635`) | No |
| `docs/identity-architecture.md` | §3 data model: add an `admin_url` line under `apps` (after line 108) | Data model doc (software-architect file list in the ticket) | No |
| `tests/test_rbac_admin_url.py` (new) | Unit tests for the helper | AC3 | No |
| `tests/test_rbac_apps_api.py` | Add `"admin_url"` to `APP_READ_KEYS` (lines ~33-46); new API and service tests | AC1-AC6 | No |
| `tests/test_cli_register_app.py` | CLI `register` guard tests | AC4 | No |
| `tests/test_openapi_contract.py` | `admin_url` on the three schemas, with a description | AC1 | No |

No ADR. The lasting decisions are Ming's OQ97–OQ103 answers, recorded in spec §8. The orchestrator or Ming ticks
those boxes and records the answers there. This diff does not edit the spec.

## Data model / migration
- Table `apps`: new column `admin_url varchar(2048) NULL`, with no default, no `server_default`, no CHECK and no index.
  The database-optimizer consult (rec. 1-2) says environment and origin rules cannot live in the DB. A https CHECK
  would contradict loopback http outside staging and production.
- Model: `admin_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)`. Use the same type and length
  in the migration, or `alembic check` shows drift.
- Stored value: the **normalized** form, `normalize_origin(scheme://authority)` + the rest of the URL byte for byte.
  Example: `HTTPS://A.MMLABS.ONLINE:443/Path#/a?x=1` becomes `https://a.mmlabs.online/Path#/a?x=1` (no query
  string is ever stored, C3; the `?` here is inside the fragment).
- Migration `migrations/versions/20261214_<rev>_adm068_apps_admin_url.py`. Generate it with
  `make migration m="adm068 apps admin_url"`, then hand-edit it:
  - `down_revision = "f3a91c5d8e27"` (current head, `20261207_f3a91c5d8e27_usr45_mail_credential_scopes.py:20`).
    Confirm with `uv run alembic heads` first.
  - `upgrade()`: `op.add_column("apps", sa.Column("admin_url", sa.String(length=2048), nullable=True))`. This is a
    metadata-only change with a brief lock and no backfill.
  - `downgrade()`: `op.drop_column("apps", "admin_url")`. The docstring must say it is **lossy** (stored URLs are
    dropped), as the USR-38 migration does (`20261126_e7b2c4f9a316_usr38_apps_super_admin_role.py`).

## API contract
No new endpoint. Changes to existing ones:

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| GET | `/api/v1/apps` | unchanged | `Page[AppRead]`, each item adds `admin_url: string \| null` | 200, 401, 403, 422 (as today) | `admin:apps:read` |
| GET | `/api/v1/apps/{key}` | unchanged | `AppRead` + `admin_url` | 200, 401, 403, 404 | `admin:apps:read` |
| POST | `/api/v1/apps` | `AppCreate` + optional `admin_url: string \| null` (absent or null = null) | `AppRead` | 201; 401; 403; 409 (as today); 422 `unprocessable` with field `admin_url`, reasons `admin_url_invalid`, `admin_url_too_long`, `admin_url_host_not_in_origins` (vs the request's `origins`), `admin_url_loopback_not_allowed` | `admin:apps:write` |
| PATCH | `/api/v1/apps/{key}` | `AppUpdate` + optional `admin_url: string \| null` (null clears, absent leaves it unchanged) | `AppRead` | 200; 401; 403 (incl. `admin:*` for any real change on the `admin` app, G1); 404; 409 adds `conflict` + `[{"field": "origins", "reason": "admin_url_origin_in_use"}]`; 422 adds the four `admin_url` reasons plus `admin_app_not_allowed` (non-null `admin_url` on the `admin` app, C4) | `admin:apps:write` (+ `admin:*` on the `admin` app when something changes) |

- Additive within v1 (R9). The new 409 can only happen once an `admin_url` is stored, so existing clients are not
  affected (api consult rec. 4).
- Schema field descriptions (OpenAPI):
  - `AppFields.admin_url`: "Link to the app's own admin UI, or null when unset. https only, at most 2048 characters,
    no query string; its origin (scheme, host, port) must be one of the app's origins. Loopback (http or https) is
    accepted only outside staging and production. Not allowed on the `admin` app. Stored normalized: scheme and host
    lowercased, default port dropped. Must not contain credentials or tokens."
  - `AppCreate.admin_url`: the same rules; absent or null = no link. Validated against this request's `origins`.
  - `AppUpdate.admin_url`: "Set, or null to clear; absent leaves it unchanged. Validated against the resulting
    origins. An empty string is refused (use null)."
- **No** `max_length`, pattern or validator on the field in Pydantic (`str | None` only). Pydantic failures use the
  `validation_error` shape `{type, loc, msg}` (`app/core/errors.py:216-229`), and AC3 needs `{field, reason}` via
  `UnprocessableError` (api consult and security F1).
- `errors=` text: POST adds `422: "Invalid admin_url (details[0].field=admin_url; reasons: admin_url_invalid,
  admin_url_too_long, admin_url_host_not_in_origins, admin_url_loopback_not_allowed)"`. PATCH extends its 409 text with
  "or origins still used by admin_url (field=origins, reason=admin_url_origin_in_use)" and its 422 text with the same
  `admin_url` reasons plus `admin_app_not_allowed` (e.g. "admin_url reasons: admin_url_invalid, admin_url_too_long,
  admin_url_host_not_in_origins, admin_url_loopback_not_allowed, admin_app_not_allowed").
- Messages never echo the URL (`UnprocessableError` docstring, R5). Use fixed messages: "Invalid admin URL",
  "Admin URL is too long", "The admin URL's origin must be one of the app's origins", "Loopback admin URLs are not
  allowed here", "The admin app has no admin URL" (C4), and the 409 "The app's admin_url uses an origin this change removes; set or clear admin_url in the
  same request".

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_rbac_admin_url.py › test_parse_normalizes_scheme_host_and_default_port` | `HTTPS://A.MMLABS.ONLINE:443/Path#/Frag` → value `https://a.mmlabs.online/Path#/Frag`, origin `https://a.mmlabs.online`; path and fragment case kept |
| `… › test_parse_bare_origin` | `https://a.mmlabs.online` is accepted and stored unchanged (empty rest) |
| `… › test_parse_query_refused` (parametrized, C3) | `https://a.mmlabs.online/admin?tab=1`, `https://a.mmlabs.online/?` (empty query), `https://a.mmlabs.online?x=1`, `https://a.mmlabs.online/a?b#c` → `admin_url_invalid` |
| `… › test_parse_question_mark_in_fragment_allowed` (C3) | `https://a.mmlabs.online/#/admin?tab=1` is accepted and stored unchanged (the `?` is part of the fragment) |
| `… › test_parse_length` | 2048 chars OK; 2049 → `admin_url_too_long`; a 3000-char malformed string → `admin_url_too_long` (length checked first) |
| `… › test_parse_invalid` (parametrized, all → `admin_url_invalid`) | `""`; leading space; tab, CR or LF inside; non-ASCII path; IDN host `bücher.mmlabs.online`; `http://a.mmlabs.online/` (http on non-loopback); `javascript:alert(1)`; `data:text/html,x`; `ftp://a.mmlabs.online/`; `https:a.mmlabs.online`; `https:/a.mmlabs.online`; `https:///evil.example`; `//a.mmlabs.online/`; `https://a.mmlabs.online\@evil.example/`; `https://a.mmlabs.online@evil.example`; `https://u:p@a.mmlabs.online/`; `https://a.mmlabs%2eonline/`; trailing-dot host `https://a.mmlabs.online./`; `https://evil.example/`; `https://api.mmlabs.online/`; `https://a.mmlabs.online:8443/`; `https://127.1/`; `https://0x7f.0.0.1/`; `https://a.mmlabs.online/%zz`; `https://a.mmlabs.online/<x>`; `https://a.mmlabs.online/"`; `https://a.mmlabs.online/{x}` |
| `… › test_parse_fragment_after_host_is_safe` | `https://a.mmlabs.online#@evil.example` → origin `https://a.mmlabs.online` (authority ends at `#`) |
| `… › test_parse_loopback_variants` | `http://localhost:3000/admin`, `https://localhost/`, `http://127.0.0.1:8080`, `http://[::1]:5173/#/admin` parse; port kept, default port dropped |
| `… › test_check_loopback_refused_in_staging_and_production` | parametrized env → `admin_url_loopback_not_allowed`, even when the loopback origin is registered |
| `… › test_check_loopback_allowed_in_local_and_test` | exact port of a registered loopback origin OK; other port → `admin_url_host_not_in_origins` (OQ98) |
| `… › test_check_origin_not_in_origins` | `https://b.mmlabs.online/` vs origins `[https://a.mmlabs.online]` → `admin_url_host_not_in_origins` |
| `… › test_error_never_echoes_value` | `str(AdminUrlError)` equals the reason, never the input |
| `… › test_origin_of` | `origin_of("https://a.mmlabs.online/x#z") == "https://a.mmlabs.online"`; also for `http://[::1]:5173/#/a` |
| `tests/test_rbac_apps_api.py › test_app_read_has_exact_keys` (update `APP_READ_KEYS`) | `admin_url` on create, list, get and PATCH responses; null by default |
| `… › test_create_app_with_admin_url` | 201, normalized value returned; GET and list return it |
| `… › test_create_app_admin_url_refused_422` (parametrized) | invalid, too_long, host_not_in_origins (host absent from the request's `origins`; also no origins at all); envelope `code == "unprocessable"`, `details == [{"field": "admin_url", "reason": R}]`, URL not in the body; no app row created |
| `… › test_patch_admin_url_set_and_clear_with_null` | set → 200; `{"admin_url": null}` → 200 and null; `test_patch_app_null_only_for_default_role` still refuses null for the other fields |
| `… › test_patch_admin_url_refused_422` (parametrized) | the same reasons on PATCH, including `""` and a URL with a query string → `admin_url_invalid`; row unchanged |
| `… › test_patch_admin_url_against_new_origins_in_same_request` | `{origins: [new], admin_url: new/...}` OK; `{origins: [new], admin_url: old-origin/...}` → 422 `admin_url_host_not_in_origins` |
| `… › test_patch_admin_url_case_variant_is_noop` | re-PATCH `HTTPS://X.MMLABS.ONLINE:443/a` against stored `https://x.mmlabs.online/a`: no audit row, `updated_at` unchanged |
| `… › test_patch_origins_removing_admin_url_origin_409` | 409, `code == "conflict"`, `details == [{"field": "origins", "reason": "admin_url_origin_in_use"}]`; origins and admin_url unchanged |
| `… › test_patch_origins_with_cleared_admin_url_ok` | `{origins: [...without], admin_url: null}` → 200 |
| `… › test_patch_origins_with_new_admin_url_ok` | `{origins: [b], admin_url: "https://b…/x"}` → 200 |
| `… › test_patch_origins_keeping_admin_url_origin_ok` | adding or removing another origin while the admin_url origin stays → 200 |
| `… › test_patch_admin_url_unknown_app_404` | 404 envelope |
| `… › test_admin_url_audited` | `app.created` changes has `admin_url {from: null, to: url}`; `app.updated` has before/after; clear → `to: null`; create without admin_url → no `admin_url` key in changes |
| `… › test_admin_url_auth_401_403` | no token → 401 on POST and PATCH; `admin:apps:read` only → 403 on POST and PATCH with `admin_url`; `admin:apps:read` GET returns `admin_url` |
| `… › test_admin_app_admin_url_refused_422` (OQ101, Ming C4) | PATCH `admin` app with `admin:*` and a valid `admin_url` whose origin is among the admin app's origins → 422, `code == "unprocessable"`, `details == [{"field": "admin_url", "reason": "admin_app_not_allowed"}]`, URL not echoed, row unchanged, no `app.updated` audit; with `admin:apps:write` only → 403 `admin_wildcard_required` (G1 runs first) plus the denied-audit row; `{"admin_url": null}` without `admin:*` → 200 no-op |
| `… › test_admin_url_loopback_env_matrix` | service level: `AppService(db_session).update(..., app_env=E)` with a loopback origin registered: `local`/`test` OK, `staging`/`production` → `UnprocessableError` reason `admin_url_loopback_not_allowed`; same for `create(..., app_env=E)` |
| `tests/test_cli_register_app.py › test_register_refuses_dropping_admin_url_origin` | existing app with `admin_url`; `register` with origins that drop its origin → exit `EXIT_FAILURE`, stderr `MSG_ADMIN_URL_IN_USE`, nothing changed |
| `… › test_register_keeps_admin_url_when_origin_kept` | register with the origin kept → OK, `admin_url` unchanged |
| `tests/test_openapi_contract.py › test_app_schemas_have_admin_url` | `admin_url` in the properties of the AppRead, AppCreate and AppUpdate components, nullable, non-empty description, no `maxLength` |

## Approach
1. **Helper** `app/modules/rbac/admin_url.py`. Pure module (R1: no settings import, no DB). The module docstring
   says messages never echo the value.
   - `parse_admin_url(value: str) -> AdminUrl` (shape only, raises `AdminUrlError(reason)`), in this order (security
     consult R-A):
     1. `len(value) > 2048` → `admin_url_too_long`.
     2. Empty, or any char outside `"!" <= c <= "~"` → `admin_url_invalid`. This covers whitespace, control
        characters and non-ASCII, and runs before any parsing (Python `urlsplit` strips tab, CR and LF; F8).
     3. `"\\" in value` → invalid.
     4. `re.fullmatch(r"([A-Za-z][A-Za-z0-9+.-]*)://([^/?#]*)(.*)", value)`. It fails when `//` is missing. The scheme
        lowercased must be `http` or `https`, and the authority must be non-empty; otherwise invalid.
     5. `"@"` or `"%"` in the authority → invalid.
     6. `origin = normalize_origin(f"{scheme}://{authority}")` (`origins.py:25-54`). A `ValueError` → invalid. This
        enforces D19: mmlabs hosts on https and the default port only, loopback on http or https and any port, no IP
        literals other than `127.0.0.1`, no trailing dot, no `api.mmlabs.online`.
     7. Rest: every char in the RFC 3986 set `A-Za-z0-9-._~:/?#[]@!$&'()*+,;=%`, and every `%` followed by two hex
        digits; otherwise invalid. The rest starts with `/`, `?`, `#` or is empty, as the regex guarantees.
     8. Query refused (Ming, C3): `"?" in rest.split("#", 1)[0]` → invalid. This includes an empty query (`/?`). A
        `?` after the first `#` belongs to the fragment and is allowed.
     9. Return `AdminUrl(value=origin + rest, origin=origin)`.
   - Never use `urlsplit().hostname` or `.netloc` (security F8).
   - `check_admin_url(url, origins, app_env)`:
     1. `is_loopback_origin(url.origin)` and `app_env in {"staging", "production"}` → `admin_url_loopback_not_allowed`.
        Explicit, because non-admin apps may store loopback origins in production (F5).
     2. `url.origin not in allowed_origins(origins, app_env)` → `admin_url_host_not_in_origins`.
   - `origin_of(stored)` returns the `scheme://authority` prefix of an already-normalized stored value (regex
     `[a-z]+://[^/?#]*`). It is used by the OQ97 guard.
2. **Model + migration** as in `## Data model / migration`. Run `uv run alembic check`.
3. **Schemas.**
   - `admin_url: str | None = Field(default=None, description=…)` on `AppCreate`, `AppUpdate` and `AppFields`.
   - Add `"admin_url"` to the exempt set in `_null_only_for_default_role`. Rename nothing. Update the `AppUpdate`
     docstring to "Null only for the role ids and admin_url".
   - `AppRead` inherits the field, so `_app_read` (`router.py:68-69`) needs no change.
4. **Service.** Add a private mapper `_admin_url_refusal(exc: AdminUrlError) -> UnprocessableError` with
   `details=[{"field": "admin_url", "reason": exc.reason}]` and a fixed message.
   - `create(data, *, actor, ctx, app_env)` → `_create(data, *, app_env)`. At the top of `_create`, before the DB
     reads: if `data.admin_url is not None`, parse, then `check_admin_url(parsed, data.origins, app_env)`, and pass
     `admin_url=parsed.value` to `App(...)`. Map `AdminUrlError` to `UnprocessableError`. `register` (line 763)
     passes `app_env=app_env`.
   - `_update`:
     - Before the `changes` loop (447-454), if `"admin_url" in fields and data.admin_url is not None`, parse it
       (`new_url`) and use `new_url.value` as the compared value. A normalized no-op is then no change, so it gets no
       G1 `admin:*` check, no audit and no `updated_at` bump (security F3, api consult).
     - `null` stays `None`, so clearing a stored URL is a change and clearing a null URL is a no-op.
     - Right after the G1 `require_super` block (456-457), before the existing admin-app `ConflictError` check (458):
       `if app.key == ADMIN_APP_KEY and changes.get("admin_url") is not None:` raise `UnprocessableError("The admin
       app has no admin URL", details=[{"field": "admin_url", "reason": "admin_app_not_allowed"}])` (Ming, C4). The
       order matches `super_admin_role_id`'s `admin_app_not_allowed` (refused after G1): a non-super caller gets 403,
       a super caller 422; shape errors from parsing still come first. `{"admin_url": null}` on the `admin` app is a
       no-op (always null).
     - After the origins block (564-570), with `resulting = changes["origins"] if "origins" in changes else
       app.origins`:
       - (a) If `new_url is not None` and (`"admin_url" in changes` or `"origins" in changes`), call
         `check_admin_url(new_url, resulting, app_env)`.
       - (b) Else, if `"admin_url" not in fields` and `"origins" in changes` and `app.admin_url is not None` and
         `origin_of(app.admin_url) not in resulting`, raise `ConflictError(…, details=[{"field": "origins",
         "reason": "admin_url_origin_in_use"}])`.
     - All of this runs under `_locked_app`, so there is no race (api consult, risks). Because `register` updates
       existing apps through `_update` (774-782), this guard covers the CLI `register` too.
   - `set_admin_origins` is **not changed** (C4): the `admin` app can never hold an `admin_url`, so no OQ97 guard is
     needed there and the break-glass `--clear` is unaffected (C5 moot).
5. **Router.** `register_app` gains `request: Request` and passes `app_env=request.app.state.settings.app_env`, using
   the same pattern as `update_app` (`router.py:180-182`). Extend the `errors=` texts as in `## API contract`.
6. **Audit.** Append `"admin_url"` to `diff.APP`. `app.created` (`service.py:386-393`) and `app.updated`
   (`429-438`) then carry it in the same transaction (R4). The CLI `register` audit (~818-835) never changes
   `admin_url`, so it needs no change.
7. **CLI.** `MSG_ADMIN_URL_IN_USE = "error: the app's admin_url uses an origin this change removes; change or clear
   admin_url through the admin API first; nothing was saved"`. Add `"admin_url_origin_in_use": (MSG_ADMIN_URL_IN_USE,
   EXIT_FAILURE)` to `_REASONS` only (`_ADMIN_ORIGIN_REASONS` unchanged, C4).
8. **Docs.** `docs/identity-architecture.md` §3, after line 108: `admin_url varchar(2048) NULL (link to the app's own
   admin UI; origin ∈ origins; ADM-068, spec §5.18)`.
9. **Tests** as listed, then `make check` and `uv run alembic check`.

Rules:
- R1: HTTP only in the router; rules in the service and helper; ORM only via the model and repo (`repo.add_app` and
  `save` are unchanged).
- R2: one migration with a downgrade.
- R3: auth classes unchanged.
- R4: same-transaction audit.
- R5: no URL in messages, details or logs.
- R6: `UnprocessableError` and `ConflictError` envelopes.
- R8: every touched endpoint has a happy path, 404, 409 and 422, and 401/403.
- R9: additive.
- R11: not touched.

## Specialist input used
- **database-optimizer.** Adopted:
  - `String(2048)` nullable, no default, no CHECK, no index (rec. 1-2).
  - Migration on head `f3a91c5d8e27` with a lossy-downgrade docstring (rec. 3).
  - Append to `diff.APP` (rec. 5).
  - Guard in the service using effective values (rec. 6).
  - Store the normalized form (open question).
  - Rejected: a migration round-trip test file. `alembic check` in CI plus the reviewer's manual
    upgrade/downgrade/upgrade is enough for one `add_column`.
- **api-platform-engineer.** Adopted:
  - The `_null_only_for_default_role` exemption.
  - Normalize before the compare.
  - All semantic checks as `UnprocessableError`, with no Pydantic `max_length`.
  - The four reasons plus the 409 reason, and the check order (length → shape → loopback → origin).
  - `app_env` passed into POST.
  - `errors=` docs.
  - The test list.
  - Refusing query strings (OQ99) and forbidding the `admin` app (OQ101): adopted after Ming's decision (C3, C4). The
    separate `set_admin_origins` guard is therefore dropped.
- **security-architect.** Adopted:
  - F1/F2/F3; F4 (break-glass `[]` never blocked) holds trivially, since `set_admin_origins` is untouched (C4).
  - F5 (explicit loopback check before the origin match).
  - F6, and F7 (pass only `scheme://authority` to `normalize_origin`; keep path case).
  - F8 (WHATWG-style split, reject `\`, `@` and `%` in the authority, printable-ASCII pre-check), F9, F10/R-B (exact
    origin match), F11.
  - R-A step order, plus the RFC 3986 character allowlist and `%HH` check on the rest. This is my reading of "not an
    absolute URL"; see C6.
  - The "must not contain credentials or tokens" sentence in the description (R-C).
  - R-C (refuse queries) and R-D (forbid the `admin` app): adopted after Ming's decision (C3, C4).
  - Open question 4 (token heuristics in the fragment): no heuristics, allowlist only.

## Assumptions
**Gate confirmations for Ming.** Ming approved the plan on 2026-12-14 (ticket notes): C1, C2 and C6–C9 as proposed;
C3 and C4 decided as the consultants recommended (applied throughout this plan); C5 moot.

- **C1 — OQ97 = (a), confirmed.** An orphaning origins change → 409 `admin_url_origin_in_use` (field `origins`) on
  PATCH and CLI `register` (not `set-admin-origins`: the `admin` app never has an `admin_url`, C4), unless the same
  PATCH sets or clears `admin_url`. The consultants
  agree. The guard tests plain membership in the new origin set, not the env-filtered set, so a stale loopback
  `admin_url` in a staging copy does not block unrelated origin edits.
- **C2 — OQ98 = exact normalized origin, proposed.** The consultants agree (it preserves the G6 cross-app guarantee,
  security F10). Side effect: `https://x.mmlabs.online:8443/…` is refused as `admin_url_invalid` (D19 already refuses
  a non-default port on mmlabs hosts), not as `admin_url_host_not_in_origins`.
- **C3 — OQ99: query strings REFUSED (decided by Ming, 2026-12-14).** Overrides the spec proposal, as the
  api-platform-engineer and security-architect recommended: the value is shown to every `admin:apps:read` holder and
  kept in audit rows, and loosening later is non-breaking (R9). Any `?` before the first `#` → `admin_url_invalid`
  (helper step 8); fragments, including a `?` inside them, stay allowed. No new reason.
- **C4 — OQ101: `admin_url` FORBIDDEN on the `admin` app (decided by Ming, 2026-12-14).** A non-null `admin_url` on
  the `admin` app → 422, field `admin_url`, reason `admin_app_not_allowed` (the name already used for
  `super_admin_role_id`), raised in `_update` after the G1 check. POST and CLI `register` cannot create the `admin`
  app (key taken / `service.py:666-669`), so `_update` is the only path. No `set_admin_origins` guard, no
  `_ADMIN_ORIGIN_REASONS` entry, no `set-admin-origins` test.
- **C5 — moot** (C4): the `admin` app never stores an `admin_url`, so `set-admin-origins --clear` cannot orphan one.
- **C6 — "not an absolute URL" refined.** The rest of the URL is limited to the RFC 3986 character set, with valid
  `%HH` escapes. This refuses `"`, `<`, `>`, `^`, `` ` ``, `{`, `|`, `}` and bad escapes as `admin_url_invalid`. No
  new reason is added.
- **C7 — OQ100, proposed.** Loopback is refused in staging and production; `https://localhost` and `[::1]` are
  accepted in local and test.
- **C8 — OQ102, proposed.** Disabling an app keeps `admin_url`. No code.
- **C9 — OQ103, proposed.** No new permission; `admin:apps:write`. admin-pan spec §5.4.1 should drop the
  `admin:apps:create` / `admin:apps:update` names (cross-repo follow-up).

**Other assumptions:**
- No other ticket is `IN_PROGRESS`, `REVIEW` or `DONE` on these files. ADM-007 is the only `IN_PROGRESS` item and
  works in deploy files, so there is no hotspot.
- Validation runs only when `admin_url` or `origins` actually changes. A PATCH of other fields never re-validates a
  stored value, so a stale loopback value copied into staging does not break unrelated edits.
- Shape errors on the `admin` app are raised before the G1 check, so a non-super caller with a malformed URL gets 422
  rather than 403. Pydantic errors already behave this way.
- Pydantic accepts any length on `admin_url`. The helper checks length first in O(1), and the request body is bounded
  by the existing request limits.
- The cross-repo follow-up for admin-pan stays out of this diff: open the link with `rel="noopener noreferrer"`
  `target="_blank"`, render only non-null values, branch on `details[].reason`, and clear with `null`, not `""`.
- Size: about 230 product lines plus about 350 test lines. The test volume makes it look large, but it is one
  coherent implement/review cycle, so there is no split.

## Blocking questions
None. Ming answered the gate confirmations (C1–C9) on 2026-12-14.

## Split proposal
None.
