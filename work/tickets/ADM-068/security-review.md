# Security review — ADM-068

## Attempt 1

**Verdict: PASS from security. No blockers (🔴) and nothing should-fix (🟡). Four 🟢 notes below.**

I couldn't run the focused tests. `pytest tests/test_rbac_admin_url.py` errored on all 46 tests with `sqlalchemy ProgrammingError`, because the shared DB fixture applies to every test, even pure unit tests, and the shared test DB was in use. Instead I ran about 30 edge-case inputs through `parse_admin_url` directly in Python (no DB). Every result matched the intended rules. I also read the full diff of `app/`, `migrations/` and the tests.

### Parser vs browser (WHATWG) parsing — `app/modules/rbac/admin_url.py`

- **Backslash, tab, CR, LF, spaces, non-ASCII, DEL:** refused before any parsing (line 41: printable ASCII only and no `\`). This closes the browser `\`-as-`/` trick and the silent tab/CR/LF stripping in Python's `urlsplit`. `https:\\a.mmlabs.online` is refused.
- **Userinfo and percent in the host:** `@` and `%` in the authority are refused (line 50). Tested: `https://a.mmlabs.online\@evil.example/`, `http://localhost:3000@evil`, `https://a.mmlabs%2eonline/`, `[::1%25eth0]`.
- **Authority split:** `[^/?#]*` matches where the browser ends the host, and backslash is already gone. `https://a.mmlabs.online#@evil.example` gives origin `a.mmlabs.online`. `https:a…`, `https:/a…`, `https:///evil` and `//a…` are refused.
- **Host and port:** checked by the existing `normalize_origin` (mmlabs.online hosts or loopback only; not `api.mmlabs.online`; no trailing dot, IP literals other than 127.0.0.1, leading-zero ports or non-default ports on mmlabs hosts). `https://a.mmlabs.online:/` (empty port) is refused, which is stricter than browsers and fine. Scheme and host are lowercased; the path keeps its case exactly. `http` is allowed only on loopback (line 56).
- **Path and fragment:** RFC 3986 characters only, and every `%` must be followed by two hex digits (line 58). `<`, `>`, `"`, `{`, `}` and malformed escapes like `%zz` are refused.
- **Query refusal:** any `?` before the first `#` is refused (line 60); a `?` inside the fragment is allowed, as the plan says. `https://a.mmlabs.online?#` is refused.
- **ReDoS:** none. All regexes run in linear time, and the 2048-character length check comes first.

### Loopback and environment rules
`check_admin_url` (lines 64–68) refuses loopback in staging and production with its own reason, then requires an exact origin match against `allowed_origins(origins, app_env)`, which already drops loopback origins there. `app_env` is a `Literal` in `config.py:40`, so an unexpected environment name can't skip the check. The environment is passed correctly through the POST and PATCH routes (`router.py`) and the CLI paths (`service.py:841, 852`).

### Exact-origin binding (`service.py`)
- **Create** (`_create`, lines 433–438) checks against the request's origins, which are already normalized.
- **PATCH** (lines 491–502, 625–640) parses first, compares the normalized form (a case variant changes nothing), and re-checks whenever `admin_url` or `origins` changes, using the resulting origins.
- **Removing the URL's origin** without touching `admin_url` gets 409 `admin_url_origin_in_use`. Clearing with null in the same request works.
- **The CLI path** gets the same 409 and maps it to its own message (`cli.py`).
- **`set_admin_origins`** (the emergency clear) doesn't go through `_update`, and the `admin` app can never hold an `admin_url`, so that clear can't be blocked.

### Authorization
Routes still require `admin:apps:write` (write) and `admin:apps:read` (read). On the `admin` app, any real change first requires `admin:*` (`require_super`, line 505), and only then does a non-null `admin_url` get 422 `admin_app_not_allowed` (lines 506–510). Tests cover 403 `admin_wildcard_required` with only `admin:apps:write`, and a 200 no-op for `{"admin_url": null}`.

### Audit
`admin_url` was added to `diff.APP` (`audit/diff.py:20`), so the before/after values land in the existing `app.created` / `app.updated` entries in the same transaction. Every refusal is raised before any write, so a refused request leaves no row change and no audit entry (asserted in the tests). Storing the URL in audit is acceptable: the field is documented as non-secret.

### No URL echo in errors or logs
`AdminUrlError` carries only the reason. `_admin_url_refusal` uses fixed messages with `details=[{field, reason}]`, and every service mapping uses `from None`. Pydantic type errors go through the handler that strips `input`/`ctx` (`core/errors.py:224`). Tests check that the URL is not in the message (`_au_details`, `test_error_never_echoes_value`).

### Migration
`migrations/versions/20261214_a8c3d5e7f912_adm068_apps_admin_url.py` adds a nullable `String(2048)` column, matching the model (`rbac/models.py:141`). The parent revision `f3a91c5d8e27` exists and no other revision branches from it. `downgrade()` drops the column; it is documented as lossy, and that is acceptable.

### Notes (🟢)
1. **`admin_url.py:21` (allowed characters): for whoever builds the UI that shows this link.** `'`, `(`, `)` and `;` are valid and allowed, as is a path like `https://a.mmlabs.online//evil.example/`. Both are safe if the UI renders the full stored value as an escaped `href` (React does this by default). They become XSS or an open redirect only if a page builds HTML by string concatenation with single-quoted attributes, or strips the origin and uses the leftover path as a relative URL (`//evil.example/` then reads as another host). Suggested follow-up: one line in the UI guidance or spec §5.18 saying to always use the full value as-is and add `rel="noopener noreferrer"`.
2. **`service.py:491–493`:** on the `admin` app, a non-super caller sending a malformed `admin_url` gets 422 before the 403. The plan says this on purpose (plan.md:221, 325). Nothing leaks: the refusal reason is about the caller's own input.
3. **`tests/test_rbac_apps_api.py:1529`:** `test_admin_app_admin_url_refused_422` uses `https://admin.mmlabs.online/x` without making sure that origin is among the `admin` app's origins, while plan.md:167 asks for a URL that would otherwise be valid. The behaviour is still right because the 422 comes before the origin check. To fully lock the ordering, seed that origin on the `admin` app first.
4. **Stale value after an environment change:** a loopback `admin_url` saved on a local database would still be served on a copied staging database. This was already accepted as low risk in consult-security-architect.md:116. Follow-up only if Ming wants it hidden on read.

### Follow-ups (out of scope)
- The shared DB fixture applies even to pure unit-test modules such as `tests/test_rbac_admin_url.py`, so they can't run while the shared test DB is busy. Consider letting pure unit tests opt out of the DB fixture.
