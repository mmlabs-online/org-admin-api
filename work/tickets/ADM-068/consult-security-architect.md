# ADM-068 security consult: `admin_url`

Read only, nothing changed. Sources: the ticket, spec §5.18 and §8 OQ97–OQ103, `app/modules/rbac/{origins,schemas,service,router}.py`, `app/modules/audit/diff.py`, `app/core/errors.py`, `app/core/config.py`.

## Threat model in brief
- **Assets:** staff browsers on admin-pan, which hold an admin session. A link there that sends staff somewhere else is a phishing or open-redirect route into admin credentials.
- **Who can set the URL:** a holder of `admin:apps:write`. For the `admin` app it takes `admin:*`.
- **Who can see it:** every holder of `admin:apps:read`, and holders of `admin:audit:read` through the audit rows. Audit rows are never rewritten, so a secret written there stays there.
- **Main abuse cases:**
  1. `javascript:` or `data:` scheme, which gives XSS in admin-pan.
  2. A URL the API's parser reads differently from the browser, so the check passes but the browser opens a host outside mmlabs.
  3. A link to an mmlabs host the app does not own, for example admin-pan's own origin.
  4. A loopback link in staging or production.
  5. A secret inside the URL, which leaks to every reader and into audit rows.

## Findings

**F1 (High if wrong, design-level): the 422 shape in the AC cannot come from Pydantic.**
- `app/core/errors.py:216-228` turns `RequestValidationError` into `validation_error` with details `{type, loc, msg}`, not `{field, reason}`.
- So a `field_validator` or `Field(max_length=2048)` on `admin_url` cannot produce `admin_url_too_long` / `admin_url_invalid` as the AC and §5.18 require.
- The host check needs the app's resulting origins anyway, which for PATCH means the stored row. So it can only live in the service, raising `UnprocessableError` with `details=[{"field":"admin_url","reason":…}]` (see `service.py:470-474` for that pattern).

**F2: `AppUpdate` rejects explicit `null` today.** `schemas.py:93-102` (`_null_only_for_default_role`) refuses null for any field that is not one of the three role ids. `admin_url` has to be added to that exempt set, otherwise "null clears" fails with a Pydantic 422.

**F3: the G1 check (`admin` app changes need `admin:*`) already covers `admin_url` if it goes through the generic diff.**
- `_update` builds `changes` from `model_fields_set` (`service.py:447-454`) and calls `require_super` for any change to the admin app (`service.py:456-457`).
- So `admin_url` on the admin app needs `admin:*` at no extra cost, and a no-op PATCH needs nothing. This holds only if the code keeps comparing the normalized stored value with the normalized new value. If it compares the raw input, a re-send of the same URL in a different letter case counts as a change.

**F4: one guard in `_update` covers the CLI `register` path, but not `set-admin-origins`.**
- `register` sends origins changes through `_update` (`service.py:774-782`), so an OQ97 guard inside `_update` covers both PATCH and `register`.
- `set_admin_origins` (`service.py:868-905`) writes `app.origins` directly and needs its own guard.
- That function is also the break-glass path: clearing with `origins == []` must work on a drifted row (`service.py:873-875`, ADM-002d). A 409 `admin_url_origin_in_use` there would block a clear during an incident.

**F5: production does not reject loopback origins for non-admin apps.**
- On PATCH, POST and `register`, loopback origins are rejected only for the `admin` app (`service.py:175`, `:670`) and elsewhere only dropped at use time by `allowed_origins` (`origins.py:70-74`). A non-admin app can store `http://localhost:3000` in production.
- The `admin_url` check has to match against `allowed_origins(resulting_origins, app_env)` and test for loopback explicitly first, so the reason is `admin_url_loopback_not_allowed` and not `host_not_in_origins`.
- `app_env` is one of `local|test|staging|production` (`config.py:40`). The OQ100 reading (refuse in staging and production) matches the existing rule.

**F6: `POST /apps` does not pass `app_env` to the service.** See `router.py:137-141` and `service.py:383`. PATCH does (`router.py:180-182`). As the ticket says, it has to be passed from the router.

**F7: `normalize_origin` (`origins.py:25-54`) is a good host check, but cannot take a URL as input.**
- It already handles: printable ASCII only (so no IDN, whitespace or control characters); trailing dot (empty label fails `_LABEL_RE`); IP literals other than 127.0.0.1 (`127.1`, `2130706433`); `0x7f.0.0.1` (not mmlabs, so refused); leading-zero ports; dropping the default port; never accepting `api.mmlabs.online`; lowercasing.
- But its regex accepts a trailing `/` (`_ORIGIN_RE`, line 16), and it expects only `scheme://authority`. Pass it the authority only, then rebuild the stored value as `normalized_origin + rest`. Do not lowercase the whole string: the path and query must stay byte for byte.

**F8: where Python `urlsplit` and the browser (WHATWG) disagree.** Do not rely on `urlsplit().hostname`:
- **Backslash:** with `https://a.mmlabs.online\@evil.example/`, `urlsplit` puts `\` in the netloc and `.hostname` gives `evil.example`. A browser treats `\` as `/`, so the host is `a.mmlabs.online`. The reverse trick works too.
- **Missing or extra slashes:** `https:a.mmlabs.online`, `https:/a.mmlabs.online` and `https:///evil.example` give `urlsplit` an empty netloc, while the browser repairs them into a host.
- **Tab, CR, LF:** Python 3.12 `urlsplit` removes them silently, so `https://a.mmlabs.on\tline.evil` passes differently than it looks. The printable-ASCII pre-check must run before any parsing.
- **Percent-encoding in the host:** browsers decode it (`%2e` becomes `.`). Refuse `%` in the authority.
- **Userinfo:** `https://a.mmlabs.online@evil.example` has browser host `evil.example`. Refuse `@` in the authority.
- **Fragment or query right after the host:** `https://a.mmlabs.online#@evil.example` is safe in both parsers because the authority ends at `#` or `?`. Split the authority the WHATWG way, ending it at the first `/`, `?`, `#` or `\`, and reject `\` anywhere.

**F9: audit wiring.** Adding `"admin_url"` to `diff.APP` (`diff.py:13-23`) covers both `app.created` (`service.py:386-393`) and `app.updated` (`service.py:429-438`) in the same transaction, and a no-op writes nothing. The CLI `register` audit (`service.py:~818-835`) is built separately, but it never changes `admin_url`, so no change is needed there.

**F10: G6 origin uniqueness stops cross-app links.** An app cannot claim another app's non-loopback origin (`service.py:399-401`, `568-570`). So matching the link against the app's own origins means app X cannot link to admin-pan's origin or to another app's admin UI. This depends on OQ98 being exact origin matching, not "host only".

**F11: XSS through the scheme is removed only by allowing `https` alone** (plus loopback `http`/`https` outside staging and production). There is no deny-list, so `javascript:`, `data:` and `vbscript:` never get through.

## Recommendations

**R-A (AC "invalid → 422"; R1, R6): one pure helper, called by the service.**
- Add `app/modules/rbac/admin_url.py` with `normalize_admin_url(value, usable_origins) -> str`. It raises a small error that carries the reason, and the service maps it to `UnprocessableError` with `details=[{"field":"admin_url","reason":r}]`. The message must never echo the value (same convention as `origins.py:6-7`).
- In the schema, use `admin_url: str | None` with no length or format rules. A loose cap such as `max_length=8192` is fine only as a denial-of-service backstop.
- Order of checks:
  1. `len > 2048` → `admin_url_too_long`. Run it first, before any regex.
  2. Empty, or any character outside `!`..`~` → `admin_url_invalid`. This covers whitespace, control characters and non-ASCII.
  3. `\` anywhere → `admin_url_invalid`.
  4. Must match `^(https?)://([^/?#]+)(.*)$`, with the scheme compared case-insensitively. A missing `//` is invalid.
  5. Authority contains `@` or `%` → `admin_url_invalid`.
  6. `origin = normalize_origin(f"{scheme}://{authority}")`. A `ValueError` here → `admin_url_invalid`.
  7. Loopback origin and `app_env in {staging, production}` → `admin_url_loopback_not_allowed`.
  8. Scheme `http` on a non-loopback host → `admin_url_invalid` (already enforced by `normalize_origin`).
  9. `origin not in allowed_origins(resulting_origins, app_env)` → `admin_url_host_not_in_origins`.
  10. The rest must start with `/`, `#` or be empty (and `?` only if OQ99 keeps queries). Allow only RFC 3986 characters, and require every `%` to be followed by two hex digits → otherwise `admin_url_invalid`.
  11. Store `origin + rest`.
- Example, as a starting point for the helper:
  ```python
  m = re.fullmatch(r"(?i)(https?)://([^/?#]+)((?:[/?#].*)?)", value)
  if m is None or "@" in m[2] or "%" in m[2]: raise _invalid()
  origin = normalize_origin(f"{m[1]}://{m[2]}")  # ValueError -> admin_url_invalid
  ```
- Unit tests should cover every case in F7 and F8, plus `HTTPS://A.MMLABS.ONLINE/Path`, which must store `https://a.mmlabs.online/Path` with the path's case kept.

**R-B (OQ98): match the exact normalized origin against `allowed_origins(...)`, not the host alone.** This keeps the F10 guarantee and the loopback port binding.

**R-C (OQ99, R5): refuse query strings in v1; allow the fragment (needed for hash-routed single-page apps).**
- The value is shown to every `admin:apps:read` holder and written into audit rows that are never rewritten (`diff.py:1-3` assumes only safe fields go in).
- Loosening later (allowing queries) is not a breaking change. Tightening after release is a breaking change inside v1 (R9).
- Use reason `admin_url_invalid`, or a dedicated `admin_url_query_not_allowed` if Ming prefers.
- Also put "must not contain credentials or tokens" in the OpenAPI description.

**R-D (OQ97, F4): use proposal (a), the 409 `admin_url_origin_in_use`, inside `_update`.**
- Put the check after the `"origins" in changes` block (`service.py:564-570`), against the locked row. `_locked_app` takes the row lock, so there is no race.
- Rule: if `admin_url` is not in `fields`, the stored `admin_url` is set, and its origin is not in `allowed_origins(new_origins, app_env)`, refuse.
- For `set_admin_origins`: if OQ101 allows `admin_url` on the admin app, a `[]` break-glass clear must never be blocked. Either clear `admin_url` in the same transaction (audited) or skip the guard when `origins == []`.
- The simpler and safer answer is the architect's recommendation: forbid `admin_url` on the `admin` app (422 `admin_app_not_allowed`). The link would only point back to admin-pan, and it removes the break-glass coupling. I recommend that over the spec's OQ101 proposal.

**R-E (AC "permissions unchanged"; G1, OQ103):**
- No new permission. Keep `admin:apps:write`.
- Add `admin_url` to the null-exempt set in `schemas.py:95-99`.
- Compare normalized values in `changes` so a no-op needs no `admin:*`.
- Update the `require_permission(... errors=...)` docs on POST and PATCH (`router.py:129-135`, `157-170`) with the new 422 reasons and the 409 reason.
- Tests:
  - 401 with no token.
  - 403 with `admin:apps:read` only.
  - 403 on the admin app without `admin:*` (if OQ101 allows it at all).
  - A denied attempt writes the denied-audit entry (`service.py:424-427`).

**R-F (AC "audit before/after"; R4):** add `"admin_url"` to `diff.APP`. Test create, update, clear to null, and a no-op PATCH that writes no row.

**R-G (cross-repo follow-up, already out of scope):** admin-pan should open the link with `rel="noopener noreferrer"` and `target="_blank"`, should not render it when it is null, and should show the host visibly next to the link.

## Risks
- **Parser drift:** if the implementer uses `urlsplit().hostname` or `netloc`, the F8 bypasses come back. Only the WHATWG-style split above is safe.
- **Lowercasing the whole URL** would corrupt paths that depend on case, and would create false changes and false `admin:*` checks.
- **Stale value after an environment change:** an app may hold a loopback `admin_url` stored in local, while staging uses a copied database. The value is then served but would not pass validation on write. Low risk; consider ignoring it on read only if Ming wants.
- **Break-glass blocked** by the OQ97 guard on `set-admin-origins` (F4).
- **Error leaks:** an `UnprocessableError` message must not contain the URL (R5, R11).

## Open questions for Ming
1. OQ99: refuse query strings (recommended), or allow them with a warning in the field description only?
2. OQ101: forbid `admin_url` on the `admin` app (recommended) or allow it? If allowed, how should a `set-admin-origins []` clear treat it: clear `admin_url` too, or skip the guard?
3. OQ100: confirm staging is treated like production, and that `https://localhost` and `[::1]` count as loopback, as in `origins.py:18`.
4. Should the fragment keep the same character allowlist as the path, or be refused if it looks like it carries a token (e.g. `#access_token=`)? I suggest the allowlist only and no heuristics.

Files: /home/user/org-admin-api/app/modules/rbac/origins.py, /home/user/org-admin-api/app/modules/rbac/schemas.py, /home/user/org-admin-api/app/modules/rbac/service.py, /home/user/org-admin-api/app/modules/rbac/router.py, /home/user/org-admin-api/app/modules/audit/diff.py, /home/user/org-admin-api/app/core/errors.py, /home/user/org-admin-api/docs/spec-v1.md (§5.18 lines 451-470, OQ97–OQ103 lines 624-631).
