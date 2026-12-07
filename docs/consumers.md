# Verifying mmlabs access tokens (for consuming apps)

How an mmlabs app gets and verifies its per-app access token (D7, ADR-0005). The worked example is
**ricotdin**; replace the app key for any other app.

Prerequisites for ricotdin, in order: USR-03c (this endpoint and JWKS), USR-03e (dynamic CORS,
done), USR-04 (verified email), USR-07 (ricotdin integration, registers its origins).

## Client libraries

[`mmlabs-online/mmlabs-auth`](https://github.com/mmlabs-online/mmlabs-auth) implements this page:

- [`@mmlabs/auth-client`](https://github.com/mmlabs-online/mmlabs-auth/blob/main/ts/README.md)
  (TypeScript): browser client and React wrapper (sign-in, account choice, per-app tokens in
  memory, join, logout, email verification, password reset).
- [`mmlabs-auth`](https://github.com/mmlabs-online/mmlabs-auth/blob/main/python/README.md)
  (Python): backend verification (JWKS, ES256 checks, role catalog cache, FastAPI
  `require_permission()`).

Install pinned to a release tag (the repository is public; no token needed):

```bash
# TypeScript: vendor the Release tarball (check its SHA-256 against the release notes)
curl -fsSLo vendor/mmlabs-auth-client-0.1.0.tgz \
  https://github.com/mmlabs-online/mmlabs-auth/releases/download/ts-v0.1.0/mmlabs-auth-client-0.1.0.tgz
pnpm add ./vendor/mmlabs-auth-client-0.1.0.tgz

# Python
uv add "mmlabs-auth[fastapi] @ git+https://github.com/mmlabs-online/mmlabs-auth@py-v0.1.0#subdirectory=python"
```

The libraries follow the contract on this page; if they disagree, this page wins and the library
gets a fix.

## Calling the identity API from the browser

CORS for `/api/v1/auth/*` echoes only the origins of active apps (ADR-0006).

- `credentials: "include"` for **login** (it reads the existing device cookie to add the account,
  and sets or rotates the cookie) and for every cookie-class call: `/token`, `/accounts`,
  `/apps/{key}/join`, `/logout`, `/verify-email/resend`. With `omit` there the browser drops
  `Set-Cookie` and sign-in or multi-account silently breaks. Only login creates the cookie; every cookie-class call may rotate it (R11),
  and logout or a 401 clears it.
- `credentials: "omit"` for **signup, forgot, verify-email and reset**: they neither read nor set
  the cookie.
- Example: `fetch(url, {credentials: "include", headers: {"Content-Type": "application/json",
  "X-MM-App": "ricotdin"}})`. The custom header forces a preflight; that is expected, and the
  credentials mode does not change whether CORS answers it.
- The page must run on a registered origin: exact scheme + host, no port, no path
  (`https://ricotdin.mmlabs.online`; a staging origin once USR-07 registers it).
- A CORS failure shows up as `TypeError: Failed to fetch`, not as a 403: check the page origin and
  the app's `origins`. A 403 `origin_not_allowed` means the origin passed CORS (it belongs to some
  app) but not this `X-MM-App`.
- 401/403/422/429 envelopes are readable; `Retry-After` is exposed on 429. A 500 is not readable
  cross-origin. Responses carry `Cache-Control: no-store`.
- Local development: run a local API (`make dev`, `http://localhost:8000`) with the SPA on
  `http://localhost:<port>` registered as an origin of the local app. Use the same host name on
  both sides (`localhost` vs `127.0.0.1` is cross-site and the cookie is not sent). A local SPA
  cannot use the production API (loopback origins are ignored there, and the request is
  cross-site). Safari may refuse `Secure`/`__Host-` cookies on `http://localhost`: use
  Chrome/Firefox or local https.

## Calling the admin API from the admin UI

For the admin UI (`admin-pan`, `https://admin-portal.mmlabs.online`) only. Admin endpoints take
**Bearer only; no cookies** (ADR-0008, ADR-0011). CORS on them is non-credentialed and echoes only
the `admin` app's origins (set with `set-admin-origins`).

- Get the token from `POST /api/v1/auth/token` like any SPA (see "Getting a token (SPA)"):
  `credentials: "include"`, `X-MM-App: admin`, `audience: "admin"`.
- Call admin endpoints with `fetch(url, {credentials: "omit", headers: {Authorization: "Bearer "
  + token, "Content-Type": "application/json"}})`. Never `credentials: "include"`, never send the
  cookie, never send `X-MM-App` (the admin preflight refuses it).
- Keep the token in memory only (not `localStorage`). Call `/auth/token` again about 60 s before
  `expires_in` runs out. Role changes show up in `GET /api/v1/me/permissions` on the next call;
  the token's `roles` claim may lag up to the token TTL (`ACCESS_TOKEN_TTL_SECONDS`, default 15
  min; 12 h in production).
- An admin token ends when its account session ends: logout of that account in **any** app on the
  same browser, logout-all, password reset, staff session revoke, or disabling the user. The next
  admin call is 401; re-mint once, and on `session_invalid` go to login. Do not decode `sid`.
- On a 401 from an admin endpoint, call `/auth/token` once; if that fails too, send the user to
  login (401 `session_invalid` from `/token` = sign in again).
- To learn the signed-in staff member's own id, roles and permissions, call
  `GET /api/v1/me/permissions` with the same Bearer token, for example
  `{"user_id": "…", "roles": ["admin:super-admin"], "permissions": ["admin:*"]}`. Do not decode the
  token for `sub`. It is a UI hint only: the API still enforces every call (403
  `permission_denied`, and `admin_wildcard_required`, `self_assignment_forbidden`,
  `self_status_change_forbidden` cannot be inferred from the list). Match with
  `has(k) = perms.includes(k) || perms.includes("admin:*")`; there is no other wildcard. Unknown
  keys may appear (additive). Empty lists mean "no admin access" (re-login). The response is
  `no-store`: keep it in memory only. Fetch on session start, after each `/auth/token` call and
  after any 403, not on every navigation.
- 401/403/404/409/422 envelopes are readable; `Retry-After`, `ETag` and `X-Request-ID` are
  exposed. 500 `internal_error` envelopes are readable too; quote `X-Request-ID` to support. Responses carry `Cache-Control: no-store`.
- **Optimistic concurrency (ADM-024).** GET, PATCH and POST 201 of an organization or an
  entitlement return a strong `ETag` (`"<microseconds since epoch of updated_at>"`). Send it back as
  `If-Match` on PATCH (optional; `*` = any): a stale, weak or malformed value gives 412
  `precondition_failed` with the current `ETag`, and nothing changes. The tag covers the stored row
  only (derived fields such as an entitlement's `active` can change under the same tag); lists carry
  no `ETag` and `If-None-Match`/304 is not supported. New `GET
  /api/v1/organizations/{org_id}/entitlements/{entitlement_id}` (`admin:entitlements:read`).
- **Role permissions (USR-24).** `GET …/role-definitions/{role_id}` and `PUT
  …/roles/{role_id}/permissions` return an `ETag` with the ADM-024 format; send it as `If-Match` on
  the PUT. A stale tag gives 412 `precondition_failed` with the current `ETag`; re-GET and
  re-apply. `updated_at` now moves on every permission-set change, including manifest pushes; it
  does not move when only derived fields change (`is_default`, `privileged`, e.g. after an app's
  default role or a permission's `is_admin` changes). The PUT response carries the new tag, so edits
  can be chained without a re-GET.
- **Role definitions (USR-26).** `GET …/role-definitions[/{role_id}]` gain `is_org_owner`
  (`apps.org_owner_role_id`) and `assignment_count`: all `role_assignments` rows of the role,
  expired and org-scoped included, the same rows that block DELETE. `0` means DELETE will not fail
  with `role_has_assignments`; it is a snapshot, so a concurrent grant can still give 409. Both are
  derived fields and do not move the ETag. Every 409 of `DELETE …/roles/{role_id}` and `PUT
  …/roles/{role_id}/permissions` carries `details[0].reason` (code `conflict`). DELETE:
  `system_role`, `default_role`, `org_owner_role`, `super_admin_role_designated`,
  `role_has_assignments`, `changed_concurrently`. PUT: `default_role_admin_permission`,
  `org_owner_admin_permission`, `default_role_org_permission`, `role_has_org_permissions`,
  `wildcard_not_allowed`, `super_admin_must_keep_wildcard`, `changed_concurrently`; the one
  exception is an is_admin permission added to a role with assignments, which answers code
  `role_has_assignments` (reason `role_has_assignments`). Messages are unchanged; key on `reason`.
- `admin-portal` cannot host the sign-up or forgot-password screens (ADM-002d); it is exempt from
  `/reset-password`, but must serve `/verify-email`.
- **Unverified staff email (USR-12).** `/auth/token` answers 403 `email_unverified`. The UI may
  call `POST /api/v1/auth/verify-email/resend` `{account_id}` with `credentials: "include"`,
  `X-MM-App: admin` (cookie class, like `/auth/token`; the only admin-context call that sends mail). 202: tell the user to
  open the link; 429: back off for `Retry-After` (1/min, 5/day per email); 409: already verified,
  call `/auth/token`; 403 `origin_not_allowed`: the account has no admin role. The link is
  `https://admin-portal.mmlabs.online/verify-email#token=...`; the page is public (outside the auth
  guard), reads `location.hash` then `history.replaceState(null, "", "/verify-email")`, sends
  `Referrer-Policy: no-referrer`, posts `POST /api/v1/auth/verify-email` with
  `credentials: "omit"` and no `X-MM-App`, and on 204 re-calls `/auth/token`.

## Getting a token (SPA)

```js
const resp = await fetch("https://api.mmlabs.online/api/v1/auth/token", {
  method: "POST",
  credentials: "include",                       // sends the __Host-mm_device cookie
  headers: { "Content-Type": "application/json", "X-MM-App": "ricotdin" },
  body: JSON.stringify({ audience: "ricotdin", account_id }),
});
// 200 {access_token, token_type: "Bearer", expires_in, audience}
```

- Keep the token **in memory only**: never in `localStorage`, `sessionStorage`, URLs or logs.
- Never log `Authorization` headers (reverse proxy, APM, Sentry breadcrumbs).
- On logout, drop the in-memory token. After a join or role change, re-mint instead of waiting for
  `exp`.
- Treat developer tokens (copied for scripts) as a 12 h password: never in committed `.env` files,
  shell history, CI logs or chat.
- Refresh it before `exp` by calling `/token` again (the cookie still allows it). There is no
  refresh token.
- Send it only to ricotdin's own backend, as `Authorization: Bearer <token>`.
- Errors (`{"error": {"code", "message", "details"}}`):

| Status / code | What to do |
|---|---|
| 401 `session_invalid` | The account (or the whole device session) is gone: re-list the accounts (USR-03b) or sign in again. |
| 403 `not_member` | Not a member of ricotdin. If `details.join_available`, offer the join flow (USR-03b). |
| 403 `email_unverified` | Ask the user to verify their email; offer "resend" (see "Email verification"). |
| 403 `audience_mismatch` | Bug: `audience` must equal the `X-MM-App` key. |
| 403 `app_header_required` / `origin_not_allowed` | Bug or misconfiguration: wrong `X-MM-App`, or the page origin is not in the app's `origins`. |
| 403 `org_access_denied` | `org_id` given but the user holds no role of this app in that org, or the org is unknown or suspended (one answer for all three). Re-list the user's orgs. |
| 422 `validation_error` / `org_not_supported` | Bug: bad body, or `org_id` sent to an app with `org_mode = none`. |
| 429 `rate_limited` | Back off for `Retry-After` seconds. |
| 500 `internal_error` | Unexpected server error; retry only idempotent calls; quote `X-Request-ID`. |

## Organizations (`org_mode = required` apps, USR-06a)

Flow for calechip: join (`/auth/apps/{key}/join`) -> `POST /api/v1/auth/orgs`
`{account_id, name, slug}` (cookie class; needs `<app>:org:create`, held at app scope by the
default role; the creator becomes the org owner) -> `GET /api/v1/auth/orgs?account_id=` (the
caller's orgs for the calling app, with their roles) -> `/auth/token` with `org_id`.

- Staff must configure the app first: `PATCH /api/v1/apps/{key}` with `org_owner_role_id`. Until
  it is set, create answers 403 `org_create_unavailable`. Keep the default role to app-level
  permissions plus `<app>:org:create`.
- The org owner role must differ from the default role (422 `same_as_default_role`; the database
  also refuses it). Mark org-level permissions `scope = org` (the default on `org_mode = required`
  apps): the default-role build (`build_default_role`, manifest sync) skips them, so `<app>:member`
  keeps app-level permissions plus `<app>:org:create` (ADR-0015).
  How an app pushes its permissions at deploy time: [auth-integration.md](auth-integration.md).
- Create errors: 403 `org_create_forbidden` (no `<app>:org:create`), `org_limit_reached`, 409
  `conflict` (slug taken; slugs are global), 422 `org_not_supported` (app has no orgs).
- A role change in an org reaches tokens within the token TTL (up to `ACCESS_TOKEN_TTL_SECONDS`: default 15 min, 12 h in production).
- Org picker: every item of `GET /api/v1/auth/orgs` carries `access`, always present: `member` (the
  account holds roles in the org; `roles` lists them) or `super_admin` (a staff holder of the app's
  designated super-admin role, ADR-0030; `roles` is `[]`). Treat unknown values as not openable. A
  `super_admin` item is opened with `/auth/token` + `org_id`; the token then carries
  `org_access: "super_admin"`. Suspended orgs appear only as `member` items, with `status`.

### Invitations (USR-06b, ADR-0014)

A member holding `<app>:org:invite` **in that org** invites an email address:
`POST /api/v1/auth/orgs/{org_id}/invitations` `{account_id, email, role}` (cookie class,
`credentials: "include"`, `X-MM-App`). `role` is a role key of the calling app: no `is_admin`
permission, and nothing beyond the inviter's own permissions in that org (the owner role is
invitable by an owner; members are removed as described under "Removing a member" below). The answer is always
`201 {id, org_id, role, expires_at}`, whether or not the address has an account, is a member, or
hit the per-address send limit: do not promise delivery. The global daily send cap answers
429 `rate_limited` with `Retry-After` instead. The mail links to
`{Origin}/accept-invitation#token=<token>`; the link works once and expires (default 7 days).

Each app implements the `/accept-invitation` page: read the token from the fragment, clear it
with `history.replaceState`, serve it with `Referrer-Policy: no-referrer`, make the user sign in
(or sign up and verify) with **exactly the invited address** (Gmail dots and plus tags are not
folded), then `POST /api/v1/auth/invitations/accept` `{account_id, token}`. Success is
`200 {org_id, roles}`; accepting also joins the app (default role) if the account is not a member,
then `/auth/token` with `org_id` works.

| Status / code | Meaning |
|---|---|
| 201 | invitation created (or silently not sent: per-address limit) |
| 429 `rate_limited` | per-IP limit, or the global daily send cap / invite share; back off for `Retry-After` |
| 403 `org_access_denied` | unknown, suspended or not-a-member org (one answer) |
| 403 `org_invite_forbidden` | no `<app>:org:invite` in that org |
| 403 `invite_role_forbidden` | the role holds an admin permission or more than the inviter has |
| 403 `invitation_limit_reached` | inviter's daily cap (default 5) or the org's pending cap |
| 403 `org_invite_unavailable` | app setup does not allow invitations (see below) |
| 403 `email_unverified` | the account's email is not verified |
| 403 `invitation_email_mismatch` | the token is for another address; not consumed |
| 422 `unknown_role` | not a role key of this app |
| 422 `token_invalid` | unknown, used, expired, revoked/superseded token or another app's; the same answer for all |

Staff configuration requirement (the S1 guard, defense in depth): the app needs
`org_mode = required`, `join_policy = open`, a default role and an org owner role, and the default
role must hold no `scope = org` permission. Otherwise invitations answer 403
`org_invite_unavailable` (create and accept; nothing is consumed). Any member holding `org:invite`
can supersede another member's pending invitation to the same address by re-inviting it (inside
the org). Residual risk: a staff-granted app-scope role that carries org-level permissions still
reaches every org token through `roles`; authorize org data from `org_roles` only (below).

### Org apps without self-service org creation (simap)

Same shape as calechip, except only staff create orgs and appoint each org's owner. Setup (staff;
CLI or admin API, no app code here):

1. `register-app --key simap --name simap --origin https://simap.mmlabs.online --join-policy open
   --org-mode required` (deploy.md "Register an app"). Loopback origins are refused in
   production: register `http://localhost:3000` only on a local API.
2. Org permissions (`POST /api/v1/apps/simap/permissions` with `"scope": "org"`, or
   `--org-permission`): `simap:org:invite` plus one admin-only key (e.g. `simap:org:manage`).
   **Never create `simap:org:create`**: it is always app scope, so the next member-role rebuild
   puts it into `simap:member` and turns on self-service org creation. Without it,
   `POST /api/v1/auth/orgs` answers 403 `org_create_forbidden`.
3. Roles (`POST /api/v1/apps/simap/roles`, then `PUT …/roles/{id}/permissions`):
   `simap:admin` = invite + admin-only key, `simap:manager` = invite, `simap:user` = none.
   `simap:member` stays empty (app scope, no org access).
4. `PATCH /api/v1/apps/simap` `{"org_owner_role_id": <simap:admin id>}` (invitations need it).
5. Per org: `POST /api/v1/organizations` `{slug, name}`; the owner signs up, verifies and joins
   simap first (a user with only org roles gets 403 `not_member` from `/auth/token`), then
   `POST /api/v1/users/{user_id}/role-assignments` `{"role_id": <simap:admin id>, "org_id"}`.

Invitations check permissions, not a role order: a role is invitable when its permissions are a
subset of the inviter's in that org. Keep each higher role a **strict** superset (admin ⊋ manager
⊋ user). If admin and manager hold the same set, a manager can invite an admin. Equal roles can
always invite each other (admin → admin, manager → manager). The default role `simap:member` can
be invited into an org (it has no permissions); simap must not treat
`org_roles == ["simap:member"]` as org access. After step 4, simap's manifest must not list
`simap:admin` in `roles` (409 `role_not_manifest_managed`); staff change its permissions.

### Reading an org's members from your backend (USR-29, ADR-0025)

`GET /api/v1/apps/{key}/orgs/{org_id}/members` with `Authorization: Bearer mmak_...` (a key with
the scope `org-members:read`, issued by staff). Server-to-server only: keep the key in your
backend deploy environment, never in a browser or mobile app, and rotate it when a staff member
who knew it leaves. There is no CORS. The key works only for its own app (`{key}`).

Query: `limit` (max 100), `offset`, `status` (`active` or `disabled`), `updated_since` (RFC 3339
with a time zone offset). The response is `Page[T]` ordered by `user_id`, with `Cache-Control:
no-store`.

| Field | Meaning |
|---|---|
| `user_id` | the account id, equal to the access-token `sub` |
| `email` | account email; `null` when `status` is `disabled` |
| `email_verified` | whether the address was verified |
| `display_name` | may be `null`; always `null` when `status` is `disabled` |
| `status` | `active` or `disabled` |
| `org_roles` | full role keys of your app held in this org, not expired, sorted |
| `joined_at` | earliest creation time of those assignments (not "joined the org"; it can move when the earliest role expires or is removed) |

Only users holding at least one org-scoped role of your app in that org are listed. Disabled users
are listed. `updated_since` is additive: it returns users changed after the time, or granted a
role after it. Removals and expiry are invisible to it, so run a full read at least daily.

| Status | Code | When |
|---|---|---|
| 401 | `unauthorized` | missing, malformed, unknown or revoked key; a deployer key or an admin token |
| 403 | `app_credential_mismatch`, `app_credential_scope`, `app_disabled` | key of another app, wrong scope, disabled app |
| 404 | `org_access_denied` | unknown org, an org with no relation to your app, or a suspended org (one answer for all; the cookie routes answer 403 with this code) |
| 422 | `org_not_supported` | your app has `org_mode = none` |
| 422 | `validation_error` | bad query (the value is not echoed) |
| 429 | `rate_limited` | per IP and per key limits; honour `Retry-After` |

Member emails are personal data: keep them on your server, store only what you need, and refresh
or delete them on the full read.

#### Pending invitations (USR-31)

`GET /api/v1/apps/{key}/orgs/{org_id}/invitations` with the same `org-members:read` key. Query:
`limit` (at most 100) and `offset`. The response is `Page[T]`, oldest first (`created_at`, then
`id`), with `Cache-Control: no-store`. No CORS; server-to-server only.

| Field | Meaning |
|---|---|
| `id` | the invitation id |
| `role` | the full role key of your app the invitation grants, e.g. `simap:member` |
| `created_at` | when it was sent |
| `expires_at` | when it stops being acceptable |

Only pending invitations of your app in that org are listed: not accepted, not revoked, and
`expires_at` after now on the server clock. There is never an email, token or inviter in the
response. Errors are the same as the member read above (401, 403, 404 `org_access_denied`, 422
`org_not_supported`, 422 `validation_error`, 429). The member and invitation reads share one per-IP
and one per-key rate limit budget.

Pending is not a seat guarantee: an invitation can still be revoked, expire, or be refused on
accept (the inviter lost the right to invite). The list is a snapshot: an item can expire right
after the read. An org whose last member of your app has left answers 404 even if invitations are
still pending.

### Removing a member (USR-30, ADR-0026)

`POST /api/v1/auth/orgs/{org_id}/members/{user_id}/remove` with `{account_id}` (the **caller's**
account; `{user_id}` is the person removed). Cookie class: `credentials: "include"`, `Origin`,
`X-MM-App`. Success is `204` with no body. The caller needs `<app>:org:remove-member` **in that
org**. Declare it in your manifest (`scope: "org"`, `is_admin: false`); staff then add it to your org
owner role, because the manifest sync does not change that role. Effect: the person's org roles of
your app in that org are deleted, and their pending invitations to it are revoked. Their account,
app-level roles and other orgs are untouched.

Who may remove whom: not yourself; not a person with an `is_admin` permission or a permission you do
not hold in that org (owners may remove co-owners); never the last owner.

| Status | Code | When |
|---|---|---|
| 401 | `session_invalid` | the account is not signed in on this device |
| 403 | `origin_not_allowed`, `email_unverified` | bad origin or app, unverified caller |
| 403 | `org_access_denied` | unknown, suspended or not-a-member org (one answer) |
| 403 | `org_remove_member_forbidden` | the caller lacks the permission in that org |
| 403 | `self_removal_forbidden`, `member_outranks_caller` | target is the caller, or holds more than the caller |
| 403 | `org_member_remove_unavailable` | your app has no org owner role set |
| 404 | `member_not_found` | the person holds no org role of your app there; a retry after success gets this too, treat it as done |
| 409 | `last_org_owner` | the removal would leave the org without an owner |
| 422 | `org_not_supported`, `validation_error` | `org_mode = none`, bad body or id |
| 429 | `rate_limited` | per IP and per user limits; honour `Retry-After` |

Token lag: access tokens issued before the removal keep the removed `org_roles` until they expire
(up to `ACCESS_TOKEN_TTL_SECONDS`, 12 h in production). `POST /auth/token` with that `org_id` is
refused (403 `org_access_denied`) at once. Before a destructive org action, re-check the person
through the member read above or force a token refresh. A removal leaves no row, so the
`updated_since` read cannot see it: run a full read.

## Metering AI usage from your backend (ADM-042, ADR-0022)

Your backend meters each AI action against the user's limit before it runs. Staff define metrics
and limits (ADM-039, ADM-040); this API keeps the counters. Server-to-server only: keys never go
to a browser or mobile app, there is no CORS, and every call is rate limited.

Keys: staff issue one per scope for your app. `MMLABS_USAGE_CREDENTIAL` is a `usage:write` key
(consume, settle, refund, and the read); `MMLABS_USAGE_READ_CREDENTIAL` is an optional `usage:read`
key (the read only). Send `Authorization: Bearer mmak_...`. A key works only for its own app.

| Call | Body | Result |
|---|---|---|
| `POST /api/v1/apps/{key}/usage/consume` | `{user_id, metric, amount, idempotency_key}` | 200: charged. 409 `usage_limit_exceeded` if it does not fit (nothing consumed) |
| `POST /api/v1/apps/{key}/usage/settle` | `{user_id, metric, amount, idempotency_key}` | 200: the actual `amount` replaces the estimate (once). Above the estimate is accepted even past the limit |
| `POST /api/v1/apps/{key}/usage/refund` | `{user_id, metric, idempotency_key}` | 200: the whole current charge is credited (once), never below 0 |
| `GET /api/v1/apps/{key}/usage/users/{user_id}?metric=` | none | 200: `{user_id, metrics: [{metric, display_name, unit, period, period_start, period_end, limit, used, remaining}]}`, active metrics only |

`metric` is the metric key, `user_id` the user's UUID (the token `sub`); no email is ever sent or
returned. Bodies are at most 2 KiB `application/json` with a `Content-Length`; unknown fields are
a 422. Amounts are positive integers up to `USAGE_MAX_AMOUNT_PER_CALL` (default 1,000,000).

Flow: consume before the action; for a duration metric consume an estimate first and settle the
actual amount after; if the action fails, refund. Use one stable `idempotency_key` per user action
(1-128 printable ASCII characters, no spaces) and reuse it on every retry and for the settle and
refund of that action. A retried consume with the same user, metric and amount returns the first
result with `replayed: true`; `limit`, `used` and `remaining` in a result are the current values
of the period the consume was charged to, not a snapshot. The same key with another user, metric
or amount is a 409 `idempotency_key_reused`. Settle and refund are accepted for 24 hours after the
consume (409 `usage_adjust_window_closed` after), and a replay of one that already happened is
still a 200. A refund after a settle credits the settled amount.

| Status | `error.code` | Meaning |
|---|---|---|
| 200 | | done or replayed |
| 401 | `unauthorized` | missing, malformed, unknown or revoked key; an admin token |
| 403 | `app_credential_mismatch`, `app_credential_scope`, `app_disabled`, `usage_user_denied` | other app's key, wrong scope, disabled app; the user is unknown, not a member of your app, or disabled |
| 404 | `usage_metric_not_found`, `usage_event_not_found` | unknown or archived metric; settle or refund of an unknown key |
| 409 | `usage_limit_exceeded`, `idempotency_key_reused`, `usage_event_state_conflict`, `usage_adjust_window_closed` | over the limit; key reuse; settle after a refund; window closed |
| 422 | `validation_error` | bad body, zero or negative amount, amount above the maximum |
| 429 | `rate_limited` | honour `Retry-After` |
| 500 | `internal_error` | unexpected server error; retry only idempotent calls (usage calls: once, same `idempotency_key`); quote `X-Request-ID` |

Failure policy: fail closed by default. An app may apply a grace (allow the action unmetered) only
on transport errors, timeouts and 5xx, never on 401, 403, 409, 422 or 429 (ADR-0022 §6; the grace
setting itself is ADM-046). Latency target: p95 under 100 ms on the server side. Use a client
timeout of 2 s and retry once with the same `idempotency_key`. Limits: per IP 1200 and per key 600
calls a minute, and 20 failed authentications a minute per IP, each multiplied by the number of API
workers (the counters are in process, ADR-0002).

## Email verification

A new account is unverified; `/token` (and join, USR-03b) answer 403 `email_unverified` until the
user opens the link from the verification email (D2, ADR-0007).

**Sign-up.** `POST /api/v1/auth/signup` **requires** `X-MM-App` and a browser `Origin` registered
for that app. Without them it answers 403 `app_header_required` (missing or malformed key) or
`origin_not_allowed` (unknown or disabled app, missing or unregistered origin) before any account
is created or any email is queued. Call it from the browser with `credentials: "omit"`: sign-up neither
reads nor sets the cookie; only login creates it. The link
points at the page origin that made the request; there is no API-wide fallback origin.

> **v1 contract change (USR-04c, 2026-11-13).** Sign-up without `X-MM-App` used to succeed (the
> link then used a fixed fallback origin); it now answers 403. This change is made inside v1 (R9)
> because no consumer used sign-up yet.

**Link format (fixed for every app):** `{origin}/verify-email#token=<43 chars>`. **Every registered
origin of an app must serve `/verify-email` and `/reset-password`** (see "Password reset"; admin-portal: `/verify-email` only, see the admin UI section). The
token is in the fragment, so it never reaches a server log. The page:

1. reads `location.hash`, then removes it at once (`history.replaceState(null, "", "/verify-email")`);
2. is served with `Referrer-Policy: no-referrer`;
3. calls

   ```js
   await fetch("https://api.mmlabs.online/api/v1/auth/verify-email", {
     method: "POST",
     credentials: "omit",
     headers: { "Content-Type": "application/json" },
     body: JSON.stringify({ token }),
   });
   ```

   (public endpoint: no cookie or `X-MM-App` needed; never send the token in a query string);
4. on 204 shows "email verified" and, if the user is signed in, fetches a new `/token`.

| Status / code | What to do |
|---|---|
| 204 | Verified (also when the email was already verified, e.g. a double click). |
| 422 `token_invalid` | Link unknown, expired (24 h), already used or replaced by a newer one: offer "resend". |
| 422 `validation_error` | Bug or truncated link. |
| 429 `rate_limited` | Back off for `Retry-After` seconds. |

**Resend** (cookie class, like `/token`): `POST /api/v1/auth/verify-email/resend` with
`{account_id}`, `credentials: "include"` and `X-MM-App`. The new link points at the calling page's
origin and invalidates earlier links. `admin` is accepted for staff only (USR-12).

| Status / code | What to do |
|---|---|
| 202 | Sent (asynchronously; delivery is not confirmed). |
| 401 `session_invalid` | Sign in again. |
| 409 `email_already_verified` | Nothing to do; fetch a new `/token`. |
| 429 `rate_limited` | At most 1 per minute and 5 per day per email (sign-up counts as the first), plus a per-IP limit; show `Retry-After`. |

## Password reset

**Forgot.** `POST /api/v1/auth/password/forgot` `{email, turnstile_token}` **requires** `X-MM-App`
and a browser `Origin` registered for that app, like sign-up (403 otherwise, before anything is
sent). Call it from the browser with `credentials: "omit"` (with `X-MM-App`, from a
registered origin). A Turnstile token is always required. The answer is **202 for every email**, registered or not:
per-email limits (1 per minute, 5 per day) and the daily send cap apply silently, so the page must
always say "if an account exists for this address, we sent a link".

| Status / code | What to do |
|---|---|
| 202 | Show "check your email" (whether or not an email was sent). |
| 403 `app_header_required` / `origin_not_allowed` | Bug: send `X-MM-App` from a registered origin. |
| 403 `turnstile_failed` | Re-run the Turnstile challenge. |
| 422 `validation_error` | Bad email or body. |
| 429 `rate_limited` | Per-IP limit; back off for `Retry-After` seconds. |

**Link format (fixed for every app):** `{origin}/reset-password#token=<43 chars>`, where `origin` is
the page origin that called forgot. The link works once and expires after **30 minutes**; a newer
link replaces older ones. The `/reset-password` page:

1. reads `location.hash`, then removes it at once (`history.replaceState(null, "", "/reset-password")`);
2. is served with `Referrer-Policy: no-referrer`;
3. asks for the new password and calls

   ```js
   await fetch("https://api.mmlabs.online/api/v1/auth/password/reset", {
     method: "POST",
     credentials: "omit",
     headers: { "Content-Type": "application/json" },
     body: JSON.stringify({ token, new_password }),
   });
   ```

   (public endpoint: no cookie or `X-MM-App` needed; never send the token in a query string);
4. on 204 shows "password changed, sign in with your new password". Reset signs nobody in and
   sets no cookie.

| Status / code | What to do |
|---|---|
| 204 | Done: send the user to sign in. |
| 422 `weak_password` | Show `details.reasons` (`too_short`, `too_common`); the link still works, let the user retry. |
| 422 `token_invalid` | Link unknown, expired (30 min), already used or replaced: offer "forgot password" again. |
| 422 `validation_error` | Bug or truncated link. |
| 429 `rate_limited` | Back off for `Retry-After` seconds. |

**Effects.** A reset ends **every signed-in session of the account** on every device (other
accounts signed in on the same device stay); the next `/token` for it answers 401
`session_invalid`, so sign in again. Admin tokens end at once; app tokens already issued stay valid until they expire
(up to `ACCESS_TOKEN_TTL_SECONDS`: default 15 min, 12 h in production). A reset also marks the email verified (the user proved
they receive mail there) and clears the login backoff for the email.

## Accounts and joining an app

### Listing the accounts on this browser

```js
const resp = await fetch("https://api.mmlabs.online/api/v1/auth/accounts", {
  credentials: "include",
  headers: { "X-MM-App": "ricotdin" },
});
// 200 {"items": [{"account_id", "email", "email_verified", "display_name"}]}
```

- Lists the accounts signed in on **this browser** (oldest first): every app on the device sees
  the same list. `account_id` is what `/token` and join take; it is not the user id.
- Use it for an account switcher or a "Continue as <account>" screen. Switching only changes the
  app's own `localStorage.mm_account_id`.
- Same errors as `/token` for the cookie and app context (401 `session_invalid`, 403
  `app_header_required` / `origin_not_allowed`, 429 `rate_limited`).

### Setting the display name

```js
const resp = await fetch("https://api.mmlabs.online/api/v1/auth/profile", {
  method: "POST",
  credentials: "include",
  headers: { "X-MM-App": "ricotdin", "Content-Type": "application/json" },
  body: JSON.stringify({ account_id, display_name: "Nguyễn Ánh" }), // null clears
});
// 200 {"account_id", "email", "email_verified", "display_name"}
```

- The account sets or clears (`null`) its own name. The email must be verified.
- The name is trimmed, NFC-normalised, runs of spaces collapse to one; 1-100 characters; no
  control, bidi, zero-width or blank-looking characters; at most 2 combining marks in a row.
  `""` is a 422 (`validation_error`; the value is never echoed).
- Errors: 401 `session_invalid`, 403 `app_header_required` / `origin_not_allowed` /
  `email_unverified`, 422, 429 `rate_limited`.
- The name is untrusted text: render it as text and key users on `sub`, never on the name.
- Tokens pick the new name up on the next issue (at most one token TTL); `GET /auth/accounts`
  and the USR-29 member read show it at once.

### Joining ("Continue as <account>")

`join_approval_unavailable` is gone from the HTTP API (it was provisional until USR-03g).

Sequence: `/token` → 403 `not_member` with `details.join_available: true` → show "Continue as
<email>" → on the user's click, join → call `/token` again.

```js
const resp = await fetch("https://api.mmlabs.online/api/v1/auth/apps/ricotdin/join", {
  method: "POST",
  credentials: "include",
  headers: { "Content-Type": "application/json", "X-MM-App": "ricotdin" },
  body: JSON.stringify({ account_id }),
});
// 200 {"status": "member"} → call /token again
// 202 {"status": "pending", "request_id": "..."} → waiting for staff approval
```

- **The click is the consent** (D8): only call join after the user chose the account on a
  "Continue as" screen, never automatically.
- The path key must be your own app (`X-MM-App`); an app cannot join users into another app.
- Idempotent: an existing member gets the same 200 and nothing changes.
- Under `join_policy = open` the user gets the app's default role (`<app>:member`) at app scope. A
  member that staff removed can join again; staff use `closed` (or tighten the role) to stop that.
- Under `join_policy = approval` join queues one request and answers 202 `pending` with its
  `request_id`; posting again returns the same id (idempotent). Staff approve (the user gets the
  app's default role at app scope) or reject. After a 202, poll `/token` (not join) at a modest
  interval or on the next app open; do not poll faster than the join rate limit. After a rejection
  the user cannot ask again for a cooldown (default 7 days): join answers 403 `join_rejected` with
  no reason, and `not_member.details.join_available` is false until it ends.
- Each `approval` app holds a bounded queue of pending requests (`JOIN_MAX_PENDING_PER_APP`,
  default 1000). When it is full, a new request answers 403 `join_queue_full` (no count, no
  `Retry-After`); an existing pending request still answers 202. `join_available` does not reflect
  the cap. Disabling a user cancels their pending requests (no cooldown).
- `not_member.details.join_available` is true for `approval` apps with a default role, unless a rejection is inside the cooldown.

| Status / code | Meaning |
|---|---|
| 200 `{"status":"member"}` | Joined now or already a member: call `/token`. |
| 401 `session_invalid` | Account not signed in on this device: re-list the accounts or sign in. |
| 403 `email_unverified` | Verify the email first (see "Email verification"). |
| 403 `join_closed` | The app does not accept joins (`admin` included). |
| 202 `{"status":"pending","request_id"}` | Waiting for staff approval (`approval` apps): poll `/token`. |
| 403 `join_rejected` | Rejected recently; try later. No reason is given. |
| 403 `join_queue_full` | The app's request queue is full; try later, contact staff if it persists. No `Retry-After`. Treat unknown 403 codes as "cannot join now". |
| 403 `join_unavailable` | The app is misconfigured (no usable default role): contact staff. |
| 403 `app_mismatch` | Bug: the path key must equal `X-MM-App`. |
| 403 `app_header_required` / `origin_not_allowed` | Bug or misconfiguration: header or origin. |
| 422 `validation_error` | Bug: bad body (only `account_id` is allowed). |
| 429 `rate_limited` | Back off for `Retry-After` seconds. |

## Reporting a bug (bug reports, ADM-028, ADM-030, ADR-0019, ADR-0023)

Your app can add a "report a bug" form. A report is **two kinds of call**: one JSON call that
creates the report (text only), then one upload call per screenshot, addressed to the id the first
call returned.

- Who can report: an account that is signed in on this browser, active, has a verified email and is
  a member of your app. `admin` cannot be a target.
- Both calls are cookie-class (see "Calling the identity API from the browser"): `credentials:
  "include"`, `X-MM-App: <your app key>`, a page on a registered origin. The cookie is
  `__Host-mm_device`; the browser sends it, your code never reads it. No `Authorization` header.
  Do not send other custom headers: CORS preflight allows only `Content-Type` and `X-MM-App`.
- Reporters cannot list or read their reports, and no email is sent when a report is handled.
  Show "report sent" and nothing more.
- `account_id` comes from `GET /api/v1/auth/accounts` (see "Listing the accounts on this browser").

### Submit the report

```js
const resp = await fetch("https://api.mmlabs.online/api/v1/auth/bug-reports", {
  method: "POST",
  credentials: "include",
  headers: { "Content-Type": "application/json", "X-MM-App": "ricotdin" },
  body: JSON.stringify({ account_id, description, page_url: location.href,
                         app_version: "1.4.2", user_agent: navigator.userAgent }),
});
// 201 {"id", "status": "open", "created_at"}
```

| Field | Rules |
|---|---|
| `account_id` | Required, UUID. |
| `description` | Required, 1-5000 characters after trimming; control characters other than newline, carriage return and tab are refused. |
| `org_id` | Optional UUID. Only for apps that use organizations; a wrong org gives 403 `org_access_denied`, an app without orgs gives 422 `org_not_supported`. |
| `page_url` | Optional, `http`/`https`, at most 2048 characters. The server keeps scheme, host and path only (query, fragment and user info are dropped), so do not rely on them. |
| `app_version` | Optional, printable ASCII, 1-64 characters. |
| `user_agent` | Optional, 1-512 characters, no control characters. |

Unknown fields are refused (422). The app comes from `X-MM-App`, never from the body.

### Upload a screenshot

```js
const resp = await fetch(
  `https://api.mmlabs.online/api/v1/auth/bug-reports/${reportId}/attachments?account_id=${accountId}`,
  {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": blob.type, "X-MM-App": "ricotdin" }, // image/png, jpeg, webp or gif
    body: blob, // raw bytes: no multipart, no filename
  },
);
// 201 {"id", "content_type", "size_bytes", "created_at"}
```

- One file per request; the body is the raw image and `Content-Type` is its type. A `Blob` or
  `File` body makes the browser set `Content-Length`, which is required (411 otherwise).
- Limits: **at most 5 images per report, at most 5 MB each**; PNG, JPEG, WebP and GIF only. The
  server checks the real type from the file's first bytes and it must equal the declared
  `Content-Type`. A file under 12 bytes is refused. **Video is not supported yet.**
- Upload within the window after the report was created: about 15 minutes by default (server
  setting, do not hard-code it). After that, or once staff marked the report done, uploads are
  refused (403 `attachment_upload_closed`).
- Upload sequentially; the per-user limit is about 10 uploads a minute. If the server is
  handling too many uploads at once, it answers 429 `attachment_upload_busy` with
  `Retry-After: 5`: wait, then retry.
- Rate limits are defaults and may change (submit: 3 per minute and 10 per day per user, 10 open
  reports per user per app; upload: 10 per minute per user). Rely on `Retry-After`, not on the numbers.

### Strip EXIF in the browser

The API does **not** re-encode images (spec §5.12): a photo's EXIF (GPS position, device, time) is
stored as sent. Your app must strip it before upload by drawing the image to a canvas and encoding
it again; the declared `Content-Type` must be the new type.

```js
async function stripExif(file) {
  const bmp = await createImageBitmap(file); // decodes without EXIF
  const canvas = document.createElement("canvas");
  canvas.width = bmp.width; canvas.height = bmp.height;
  canvas.getContext("2d").drawImage(bmp, 0, 0);
  const type = file.type === "image/jpeg" ? "image/jpeg" : "image/png"; // anything but JPEG becomes PNG
  return new Promise((ok) => canvas.toBlob(ok, type, 0.9)); // blob.type is the new type
}
```

- A GIF loses its animation (only the first frame is kept). Re-check the size afterwards: a PNG of a
  large screenshot can exceed 5 MB, so scale it down or use `image/jpeg`/`image/webp`.
- Screenshots your app captures itself (for example from a canvas) have no EXIF but need the same size check.

### Errors

| Status / code | Call | Meaning and client action |
|---|---|---|
| 401 `session_invalid` | both | Not signed in on this device: sign in again. |
| 403 `email_unverified` | both | Verify the email first (see "Email verification"). |
| 403 `not_member` | submit | Join the app first (`details.join_available`; see "Joining"). |
| 403 `org_access_denied` | submit | The account is not in that org: bug in your form. |
| 403 `app_header_required` / `origin_not_allowed` | both | Bug or misconfiguration: header or origin (also for `X-MM-App: admin`). |
| 403 `attachment_upload_denied` | upload | Not your report, another app's, or unknown. One answer for all three: stop. |
| 403 `attachment_upload_closed` | upload | `details.reason` is `report_done` or `window_expired`: stop, do not retry. |
| 409 `attachment_limit_reached` | upload | The report has 5 images already (`details.limit`): stop. |
| 411 `length_required` | upload | No `Content-Length`: send a `Blob`/`File`, not a stream. |
| 413 `payload_too_large` | upload | Over 5 MB: shrink the image, tell the user. |
| 415 `unsupported_media_type` | upload | Not PNG/JPEG/WebP/GIF, type does not match the bytes, or under 12 bytes: tell the user. |
| 422 `validation_error` | both | Bug: bad field or query. On submit also `org_not_supported`. |
| 422 `attachment_incomplete` | upload | The body was shorter than `Content-Length` or stalled (30 s): retry once. |
| 429 `rate_limited` | both | Wait `Retry-After` seconds, then retry. |
| 429 `attachment_upload_busy` | upload | The server is handling too many uploads right now (`Retry-After: 5`): wait, then retry. |
| 429 `bug_report_daily_limit` / `bug_report_open_limit` | submit | Too many reports (`details.limit` for the open limit): tell the user, do not retry now. |
| 503 `attachment_storage_unavailable` | upload | Image storage is down or switched off; the report itself is saved. See "503 on upload" below. |

#### 503 on upload

503 `attachment_storage_unavailable` is part of the upload contract (ADR-0023): the server could
not store the image, and the report is unaffected. Read `details.retryable`:

- **`true`, with `Retry-After: 30`**: storage is briefly unavailable or busy (timeout, outage,
  rate limit). Retry the same file after `Retry-After` seconds while the upload window is open;
  after 2–3 tries give up on that file.
- **`false`, no `Retry-After`**: retrying will not help: attachments are switched off on the
  server, or storage refused for a reason staff must fix (credentials, quota). Do not retry, and
  skip the remaining files of that report (they will fail the same way). Show for example
  "Report sent. Screenshots could not be attached right now." and do not offer a retry button.

A 503 with any other code (`service_unavailable`), or one without the API's error envelope, comes
from elsewhere (gateway, deploy): treat it like a network error.

### When one file fails

The report exists as soon as submit returns 201, and a failed upload never removes it. So:

1. Submit first; keep the `id`.
2. Upload the files one by one, collecting the ones that fail (each upload has its own response,
   there is no combined result).
3. Retry only the retryable cases above (429, 503 with `details.retryable`, one retry for
   `attachment_incomplete`), honouring `Retry-After`. Do not retry 403, 409, 413 or 415.
4. Show "report sent" and, if some files failed, say which ones did not upload. A half-uploaded
   file is cleaned up by the server; it is not your concern.

```js
const failed = [];
for (const file of files) {
  try {
    const r = await uploadScreenshot(reportId, await stripExif(file)); // the call shown above
    if (!r.ok) failed.push({ name: file.name, code: (await r.json()).error.code });
  } catch { failed.push({ name: file.name, code: "network" }); }
}
```

### Privacy: tell users before they attach

A screenshot can show other people's data, emails, tokens or secrets. Say so next to the file
picker; blurring or cropping is your app's choice. Screenshots are stored in a Google Drive account
outside the mmlabs database, and are deleted 90 days after the report is marked done; a report and
any remaining attachments are deleted 365 days after it was created.

## Verifying (backend) checklist

1. Pin `algorithms=["ES256"]`. Never read the algorithm from the token.
2. Get keys only from `https://api.mmlabs.online/.well-known/jwks.json`. Never from token headers
   (`jku`, `x5u`, `jwk`).
3. Select the key by `kid`. Cache the JWKS (at most 1 h; the server sends `max-age=300`). On an
   unknown `kid`, refetch at most once a minute.
4. Require `iss == "https://api.mmlabs.online"` exactly, and `aud` must be a **string** equal to
   `"ricotdin"` (a list is rejected; PyJWT `strict_aud=True`).
5. Require `exp`, `iat`, `sub`, `jti`. Leeway at most 60 s (30 s recommended).
6. Require header `typ == "at+jwt"` and claim `email_verified is True`.
7. Map `roles` to permissions only through ricotdin's own role catalog
   (`GET /api/v1/apps/ricotdin/roles`).
8. Never log tokens.
9. Use `PyJWT[crypto]>=2.10.1` (2.10.0 has CVE-2024-53861, a partial `iss` match; also needed
   for `strict_aud`).
10. Set a `User-Agent` on the JWKS fetch: Cloudflare may block the urllib default.
11. Revocation lag: a logout, a disabled user, a display-name change, a removed role or org role, a suspended org, an entitlement disable, revoke, plan or limit change and an
    expired assignment reach a token only at its `exp` (up to `ACCESS_TOKEN_TTL_SECONDS`: default 15 min, 12 h in production).
    Apps that need faster revocation check server-side, as the admin API does, or keep an
    app-local deny list by `sub`. Only `aud=admin` tokens are session-bound, and that check is
    server-side in the admin API.
12. Never cache an authorization decision beyond the request. Map `roles` through the catalog per
    request. Do not turn a token into a longer app session; any app session must end at or before
    the token's `exp`.
13. Sensitive or destructive actions may require a fresh token. Refuse `now - iat > N` (for example
    900 s) with 401; the SPA silently re-mints through `/auth/token`, which re-checks status,
    verification, membership and roles.
14. Do not add your own maximum-age check below the TTL for ordinary requests; tokens up to the TTL
    are valid.
15. `name` is untrusted user text: render it as text only (never as HTML), never use it for
    identity or authorization (key users on `sub`), expect it to be absent and up to the token TTL
    stale, and never log decoded claims.

`sub` is the mmlabs user id (stable across devices). Claims: `iss`, `aud`, `sub`, `email`,
`email_verified`, `roles`, `org` (only when the token was requested with `org_id`; the org UUID
as a string), `org_roles` (only with `org`: the sorted role keys held in that org only), `ent`
(only with `org`, see Entitlements below), `org_access` (only `"super_admin"`, only on a staff super-admin org token, see below; absent otherwise), `name` (optional display name; app tokens only; absent when the user has none; never require it), `iat`, `exp`, `jti`, `sid` (only in `aud=admin` tokens; consumer tokens never carry it; never require it).

For `org_mode = required` apps (calechip): `roles` mixes scopes (app-scope roles plus the roles
held in the `org` org). Authorize org-scoped data and actions **only** from `org_roles`, mapped
through the role catalog, and scope all data by the `org` claim. Use `roles` of a token **without**
`org_id` for app-level actions (create or pick an org). Never authorize org data from the `roles`
of an org token. If `org` is present and `org_roles` is absent, reject the token. When staff change
`org_mode` from `none` to `required`, they mark org-level permissions `scope = org` first (ADR-0015). A flip back to `none` is refused (409 `org_mode_in_use`) while the app has org entitlements or org-scoped role assignments.

**The single exception: staff super-admin org tokens (ADR-0030 §7).** A staff holder of your app's
designated super-admin role can get an org token for an org they are not a member of. Grant
super-admin powers in an org only if **all** hold: the token is fully verified (signature, `iss`,
`aud` = your app, `exp`, `typ`); `org` is present; `org_access == "super_admin"` (exact string; a
missing key, any other value or type means no super-admin access); and `roles` contains your
app's designated super-admin role key (configured in your app, e.g. `simap:super-admin`). Then
treat the caller as holding every `scope = org` permission of your app (from the role catalog) in
the `org` org only, plus the app-scope permissions of its `roles` as usual. Never infer access from
an empty `org_roles` (`[]` grants nothing). This is the only exception to "authorize org data only
from `org_roles`". Log `sub` and `jti` for staff actions and show staff as staff in your UI. These
tokens last up to `SUPER_ADMIN_ORG_TOKEN_TTL_SECONDS` (1 h in production), carry no `sid` and
survive logout until `exp`; read `expires_in`, do not assume 12 h. A holder who is also a member of
the org gets a normal member token (no `org_access`).

### Entitlements (`ent`)

- `ent` is authoritative only after full verification (signature, `iss`, `aud` = your app, `exp`,
  `typ`) and only together with `org`. It describes the `org` org for the `aud` app only, so
  scope enforcement by `org`.
- `ent: null` on an org token means not entitled (no row, disabled, or app disabled). Fail closed.
  An org token with no `ent` key was minted before the ADM-018 release: treat it as not entitled
  too, or re-mint.
- Rollout: start enforcing at least TTL plus leeway (about 12.5 h) after the release, or only for
  tokens with `iat` at or after the release time. Staff must grant entitlements (calechip has none
  yet) before a product enforces anything.
- Do not reject a token for `ent` being `null`. Identity and roles stay valid. `ent` grants
  nothing alone: access still comes from `org_roles` through the catalog.
- `limits` are ceilings. Enforce them server-side against your own usage counts on every request.
  The browser may show plan or limits as a UI hint only; never trust values sent back by the
  client.
- A missing limit key means the app's own default (recommended 0 or deny), never unlimited.
  Ignore unknown keys. Values are integers in 0..2^53-1 (JS-safe).
- Staleness: disable, revoke, plan or limit changes reach a token only at `exp` (up to 12 h in
  production). Use `iat` for the snapshot age and require a fresh token for quota-consuming or
  high-value actions (item 13).
- Do not cache `ent` beyond the request (item 12).
- `plan` and `limits` are visible to every org member.
- Token size is up to about 5 KB, so do not store the token in a cookie.

Follow-up (not in this API): `mmlabs-auth` needs an `ent` accessor (None unless `org`), an `org_roles` accessor, a
`require_org_permission(k)` that maps only `org_roles` through the catalog, rejection of a token
with `org` and no `org_roles`, an `org_access` accessor with the super-admin exception in
`require_org_permission`, and a release before calechip relies on it.

Python backends: prefer `mmlabs-auth`, which implements this checklist; the sketch stays for
other stacks.

## PyJWT sketch

```python
import jwt
from jwt import PyJWKClient

ISSUER = "https://api.mmlabs.online"
jwks = PyJWKClient(
    f"{ISSUER}/.well-known/jwks.json",
    cache_jwk_set=True,
    lifespan=300,
    headers={"User-Agent": "ricotdin-backend"},
)


def verify(token: str) -> dict:
    if jwt.get_unverified_header(token).get("typ") != "at+jwt":
        raise jwt.InvalidTokenError("typ")
    key = jwks.get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        key,
        algorithms=["ES256"],
        audience="ricotdin",
        issuer=ISSUER,
        leeway=30,
        options={"require": ["exp", "iat", "sub", "jti", "iss", "aud"], "strict_aud": True},
    )
    if claims.get("email_verified") is not True:
        raise jwt.InvalidTokenError("email_verified")
    return claims
```

The server's own tests run the same checks (`tests/jwt_verifier.py`).

## Verifying app credentials (mail-service only; USR-45, ADR-0031)

Only the `mail-service` app calls this. Callers of mail-service hold a `mail:send` app credential
(any enabled app, `admin` included); mail-service cannot verify it alone because keys are stored
as hashes, so it asks this API. Server-to-server only, no CORS, never cached by this API.

Your key: `credentials:introspect` (issued by staff for the `mail-service` app only), in
mail-service's runtime deploy environment only.

`POST /api/v1/app-credentials/introspect` with `Authorization: Bearer mmak_...` (your key) and
`{"token": "mmak_..."}` (at most 1 KiB):

| Status | Body | Meaning |
|---|---|---|
| 200 | `{"active": true, "app_key": "...", "scope": "mail:send"}` | an active `mail:send` key of an active app |
| 200 | `{"active": false}` | anything else (unknown, malformed, wrong secret, revoked, other scope, disabled app, other key type); one body, no reason |
| 401, 403 | error envelope | your own key is missing, wrong, of another app or scope, or the app is disabled |
| 411, 413, 415, 422 | error envelope | bad request body |
| 429 | `rate_limited` | per IP (600/60 s), per key (600/60 s) or failed-auth (20/60 s) limit; honour `Retry-After` |

Obligations for mail-service:
- Only `200` with `active: true` grants access; `{"active": false}` rejects the caller (401).
- Check the `mmak_` format locally before calling; never send anything else.
- Positive cache at most 60 s; negative cache of `active: false` 60 s, keyed by the SHA-256 of the
  token, bounded size. A revoked key works for at most 60 s plus one request.
- Any non-200 (401, 403, 429, 5xx, timeout) is "unavailable", never `active: false` and never
  active: answer `503 auth_unavailable`.
- Stale-on-error is bounded: a cached positive entry may be served at most 15 min past its expiry
  while introspection is unavailable, never indefinitely.
- Apply a per-IP limit before introspecting; keep the introspection key out of logs.
