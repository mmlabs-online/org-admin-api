# Deploy runbook (ADM-007)

org-admin-api runs on the mmlabs home server (Mac, self-hosted runner `macbook-runner`) and is served at
**https://api.mmlabs.online** through the shared Cloudflare Tunnel. How it runs is defined in
`mmlabs-online/deployment` (`apps/org-admin-api/`, `.github/workflows/deploy-org-admin-api.yml`).
Only the owner merges in either repository.

## Flow

```
push branch release/X.Y.Z (from main) ─► release.yml (GitHub runner)
                                   ├─ check: commit on main, version new and higher than every tag; create tag vX.Y.Z
                                   ├─ build image mingming21400/org-admin-api:vX.Y.Z (linux/amd64), push to Docker Hub
                                   ├─ smoke test: run the pushed image, GET /healthz
                                   └─ open PR release/org-admin-api-vX.Y.Z on mmlabs-online/deployment
                                        (only apps/org-admin-api/release.env: image@digest + version)
owner merges that PR ─────────────► deploy-org-admin-api (Mac runner)
                                   1. check release.env
                                   2. write ~/.config/org-admin-api/org-admin-api.env (DATABASE_URL)
                                   3. pull image
                                   4. pg_dump of all databases (pg-backup sidecar), right before migrating
                                   5. alembic upgrade head (one-shot `migrate` service)   ── fail → stop, old API keeps running
                                   6. replace the API, wait for /readyz                   ── fail → restore previous image, push revert
```

Release a version: create a branch `release/X.Y.Z` from the current `main` and push it. Either on
GitHub (branch dropdown → type `release/0.1.0` → "Create branch release/0.1.0 from main"), or:

```bash
git fetch origin && git push origin origin/main:refs/heads/release/0.1.0
```

The workflow refuses a commit that is not on main, a version that already exists or is not higher
than the latest tag, and a branch name that is not `release/X.Y.Z`. It creates the tag itself.
`/healthz` then reports `"version": "v0.1.0"`. Never commit to a release branch directly.

## Database

- The **shared Postgres 17** of the deployment repo (`postgres/`), database and role **`org_admin`**, on the
  internal `db` network. No port is published. Created by `postgres/scripts/add-app-db.sh org_admin`.
- Data lives in the shared external volume `pgdata`. Redeploys only recreate the `org-admin-api`
  container; Postgres is not touched, so **data survives every redeploy**. Never run
  `docker compose down -v` or any `docker volume rm/prune` on the server (the deployment repo's
  `volume-safety` check blocks them in PRs).
- Backups: nightly dumps (7 daily / 4 weekly / 6 monthly) + encrypted offsite copy, plus one dump at
  every deploy before migrations. Restore: `ops/backup/RESTORE.md` in the deployment repo.
- The password is committed in the (private) deployment repo at `postgres/secrets/apps/org_admin.password`,
  as for every app there. The deploy turns it into `DATABASE_URL` on the host; it never appears in logs.

## Required runtime config

**In production the deploy writes all of these itself** (`mmlabs-online/deployment`,
`deploy-org-admin-api.yml` → step `envfile`, on every run): `TRUSTED_PROXY_CIDRS` from
`docker network inspect web`; `IDENTITY_HMAC_KEY` and `JWT_SIGNING_KEY` generated **on the Mac** the
first time and kept in `~/.config/org-admin-api/secrets/` (`identity_hmac_key`,
`jwt_signing_key.b64`, mode 0600), never in git, GitHub secrets or logs; `JWT_ISSUER` in
`apps/org-admin-api/compose.yml`. Nothing to set by hand; the details below are for other
environments and for rotation.

- **`APP_ENV`** (ADM-002d): required, and set explicitly, whenever `DATABASE_URL` is not a
  loopback host. Production sets `APP_ENV: production` in `apps/org-admin-api/compose.yml` →
  `x-app.environment`; local `docker-compose.yml` sets `local`. When it is missing (or empty),
  **the API, `migrate` and the CLI refuse to start** instead of falling back to `local`.
- **`TRUSTED_PROXY_CIDRS`** (ADM-011): the CIDR(s) of the Docker network cloudflared reaches the
  API on (`web`). Without it every client shares one rate-limit bucket, so in staging/production
  **both `migrate` and the API refuse to start** when it is empty or unsafe (deploy step 5 fails,
  the old API keeps running).
  - Production: written into the env file by the deploy from the `web` network's subnet(s). Not a
    secret.
  - Format: a **JSON list**, e.g. `TRUSTED_PROXY_CIDRS=["172.18.0.0/16"]` in an env file (quote it,
    `'["…"]'`, in YAML). A bare `172.18.0.0/16` fails to parse.
  - Rules: private networks only, no `/0`, IPv4 prefix ≥ /8, IPv6 prefix ≥ /48.
  - Find the subnet: `docker network inspect web -f '{{(index .IPAM.Config 0).Subnet}}'`. Better:
    pin the `web` subnet, give cloudflared a fixed IP and trust that `/32`.
- **`IDENTITY_HMAC_KEY`** (USR-03): secret key for the per-email login failure counters
  (`login_failures.email_hmac` = HMAC-SHA256 of the normalized email; ADR-0002 §5). At least 32
  random characters, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`. In
  staging/production **both `migrate` and the API refuse to start** without it (or with a shorter
  value), so set it before deploying the release that contains USR-03.
  - It is a secret. Production: generated on the host by the deploy (64 hex chars) and written to
    the env file; never in `compose.yml`, the image or logs.
  - Never rotate it casually: a new key orphans every stored counter, which resets login backoff
    and the Turnstile-after-3 requirement for every email (old rows become dead weight).
- **`JWT_SIGNING_KEY`** (USR-03c, ADR-0005): the access-token signing key, **base64 of a PEM
  P-256 private key on one line**. Secret: put it in the env file written by the deploy (like
  `IDENTITY_HMAC_KEY`), never in `compose.yml`, the image or logs.
  - Production: generated on the host by the deploy the first time. Elsewhere generate with
    `openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 | base64 | tr -d '\n'`.
    Use a different key per environment.
  - In staging/production **both `migrate` and the API refuse to start** without a valid key, so
    the deployment repo must provide it **before** the release PR that contains USR-03c is merged.
    Otherwise deploy step 5 fails and the old API keeps running.
  - The `kid` is derived from the key (RFC 7638 thumbprint); the API logs it at startup
    (`jwt_keys_loaded signing_kid=…`), never the key.
- **`JWT_ISSUER`** (USR-03c): the token `iss`, `https://api.mmlabs.online` in production. Not a
  secret: set it in `apps/org-admin-api/compose.yml` → `x-app.environment`. Required in
  staging/production, `https://<host>` with no path, port or trailing slash. **Never change it**:
  every consumer pins it.
- **`JWT_PUBLIC_KEYS_EXTRA`** (USR-03c): JSON list (in a quoted string, like
  `TRUSTED_PROXY_CIDRS`) of base64 public PEMs that the JWKS publishes next to the signing key.
  Not a secret (`compose.yml`). Empty except during a rotation (below). Holds only this
  service's own previous/next public keys: `verify_access_token` trusts every key in it, so any
  key placed there can mint admin tokens.
- **`API_DOCS_ENABLED`** (ADM-002b, optional): `true`/`false` for Swagger UI (`/docs`) and
  `/openapi.json`. Unset: off in production, on elsewhere. Not a secret.

- **`GOOGLE_DRIVE_*`** (ADM-027, optional): four keys, all or none, for bug-report attachments in
  Google Drive. See "Attachments — Google Drive (ADM-027)" below.

Done in `mmlabs-online/deployment` (PRs #52, #53, 2026-11-12) before the first release with
USR-03c.

## Email (USR-04)

Verification links are sent through Gmail SMTP (`smtp.gmail.com:587`, STARTTLS required,
certificate checked) behind `EmailSender` (ADR-0007). Sending happens in-process after the
request commits, with retry; a restart loses queued mail and users press resend. On a clean stop
the API drains queued mail for up to 5 s, then logs `email_dropped reason=shutdown count=N`
(USR-04d); a message cut off mid-send may still have been delivered.

| Key | Secret | Notes |
|---|---|---|
| `SMTP_USERNAME` | no (but keep it out of git) | Gmail address of the shared mmlabs sender account. Required in staging/production. |
| `SMTP_PASSWORD` | **yes** | Gmail **App Password** (16 letters). Required in staging/production. |
| `EMAIL_FROM` | no | Optional; defaults to `SMTP_USERNAME` (Gmail rewrites other From addresses). |
| `EMAIL_DAILY_CAP` | no | Global sends per rolling 24 h, default 300. |
| `SMTP_HOST`, `SMTP_PORT` | no | Defaults `smtp.gmail.com`, `587`. |
| `VERIFY_EMAIL_RATE_LIMIT`, `VERIFY_EMAIL_RATE_WINDOW_SECONDS` | no | Per-IP limit on `POST /auth/verify-email`, default 20 / 60 s. |

In staging/production **both `migrate` and the API refuse to start** without `SMTP_USERNAME` and
`SMTP_PASSWORD`. Error messages name the key, never the value. Email links always use the
requesting app's validated `Origin` (USR-04c); there is no link-base key.

### Deploy prerequisites (owner, separate PR in `mmlabs-online/deployment`)

Merge this **before** the release PR that contains USR-04, otherwise `migrate` refuses to start
and the old API keeps running. A value written by hand on the Mac is lost on the next deploy (the
env file is rewritten every run).

1. On the shared Gmail account (the one the mmlabs site uses, owner note 2026-11-12) create a
   **separate App Password** named for org-admin-api, so it can be revoked without touching the
   site.
2. Add GitHub Actions secrets `ORG_ADMIN_SMTP_USERNAME` and `ORG_ADMIN_SMTP_PASSWORD` in the
   deployment repo, ideally in an Environment that only `main` can deploy.
3. `deploy-org-admin-api.yml`, step `envfile`: pass them through `env:`; fail before `pull` when
   missing; validate (address regex; App Password `^[a-z]{16}$` after removing spaces) so a newline
   cannot inject lines; write with `printf 'SMTP_USERNAME=%s\n'` / `printf 'SMTP_PASSWORD=%s\n'`;
   update the "No GitHub secrets" comment and the README.
4. `apps/org-admin-api/compose.yml` → `x-app.environment`: optional `EMAIL_FROM`,
   `EMAIL_DAILY_CAP`. No link-base key is needed: `EMAIL_LINK_BASE_URL` was removed (USR-04c), a
   leftover value is ignored, so that compose line can be dropped at any time.

### Gmail limits (runbook)

- Gmail allows about **500 messages/day** on a consumer account (about 2,000 on Workspace), counted
  over a rolling 24 h and **shared with the mmlabs site**. `EMAIL_DAILY_CAP` (default 300) keeps
  this service below that.
- Symptoms: log `email_quota_exceeded` (Gmail answered `550 5.4.5`; sending pauses for 1 h and
  queued mail is dropped with `email_dropped reason=paused`), `email_not_sent reason=daily_cap`
  (our own cap), users getting 429 on resend.
- What to do: wait for the rolling window to pass (users can resend later; limits still apply);
  find the traffic source (sign-up spikes, the site's own mail); lower or raise `EMAIL_DAILY_CAP`
  (redeploy); for lasting volume move to Workspace or another provider.
- **Switch provider:** add a new `EmailSender` implementation and a branch in
  `build_email_sender` (`app/modules/email/sender.py`) with its env keys; no API or schema change.
- **App Password rotation:** create a new App Password, update the GitHub secret, redeploy, then
  revoke the old one. A revoked or wrong password logs `email_auth_failed` and pauses sending for
  1 h.
- **Smoke check after deploy:** sign up a test address and look for `email_sent purpose=verify`
  in the API logs (startup logs `email_sender=gmail`). Logs never contain addresses, links or
  tokens.

### Email alerts (runbook)

Check the last day's events (no log aggregation exists today; wiring these patterns into an
alerting tool is a follow-up):

```bash
docker compose -p org-admin-api logs --since 24h org-admin-api | grep -E 'email_(not_sent|quota_exceeded|auth_failed|dropped)'
```

| Event | Meaning | Check | Action |
|---|---|---|---|
| `email_quota_exceeded` | Gmail answered `550 5.4.5`; sending paused 1 h | Gmail account's sent volume, the site's own mail | **Same day.** See "Gmail limits" above |
| `email_auth_failed` | App Password revoked or wrong; sending paused 1 h | GitHub secret and the App Password on the Gmail account | **Same day.** Rotate per "Gmail limits" above |
| `email_not_sent reason=daily_cap` | Our total `EMAIL_DAILY_CAP` is reached | Sign-up spikes, forgot floods (per-IP 429s) | Find the source; consider `EMAIL_DAILY_CAP` |
| `email_not_sent reason=purpose_cap purpose=reset` | Reset used its 40 % share | Per-IP 429s and Turnstile failures on forgot | Repeated: likely forgot abuse; verification keeps its share |
| `email_not_sent reason=purpose_cap purpose=verify` | Verification used its 70 % share | Sign-up volume | Repeated: sign-up spam; reset keeps its share |
| `invitation_not_sent reason=purpose_cap` (or `daily_cap`, `target_limit`) | Invitations used their 10 % share or the global cap (answered 429), or the per-target limit (silent 201) | Heavy invite use | Repeated: invite abuse; verify and reset keep their floors |
| `email_dropped reason=paused\|queue_full\|shutdown` | Mail dropped while paused, with a full queue, or at a stop | The event before it (quota/auth), traffic, deploy time | Users resend; investigate repeated `queue_full` |

Alert rule: any `email_quota_exceeded` or `email_auth_failed` → act the same day;
`daily_cap` / `purpose_cap` more than a few per day → investigate. Logs carry event, purpose and
user id only, never addresses, links or tokens.

## Browser origins (CORS)

No env var (USR-03e, ADR-0006). The API echoes the origins of **active** apps (`apps.origins`,
D19) with credentials, for `/api/v1/auth/*` only. Register or update an app's origins with the
USR-07 CLI, see "Register an app" below (or the admin API later). Changes made through the API process apply at once; changes
from the CLI or manual SQL apply within 60 s. Loopback origins are ignored in staging/production.
The `admin` app's origins are set only with `set-admin-origins` (see "Set admin origins (ADM-002c)").
A stale `CORS_ORIGINS` in the deployment env file is ignored and can be deleted from
`mmlabs-online/deployment`. The Bearer admin routes get non-credentialed CORS from
`apps[admin].origins` only (ADM-012, ADR-0011).

### Admin UI CORS (ADM-012)

After the release containing ADM-012 is deployed:

1. Run `set-admin-origins --origin https://admin-portal.mmlabs.online` through `ops-org-admin-api`
   (see "Set admin origins (ADM-002c)"): `dry_run` first, then for real. During a host move keep
   the old origin as the second allowed one (this does not apply to `admin.mmlabs.online`, which was
   never a live admin UI host; do not keep it).
2. Wait 60 s (the CLI is another process; the API's origin cache has a 60 s TTL).
3. If `TURNSTILE_ALLOWED_HOSTNAMES` is non-empty in the deployment compose, add
   `admin-portal.mmlabs.online` to it. This is a `mmlabs-online/deployment` change for the
   owner, not in this repo.
4. Verify: `curl -si -X OPTIONS -H 'Origin: https://admin-portal.mmlabs.online' -H
   'Access-Control-Request-Method: GET' -H 'Access-Control-Request-Headers: authorization'
   https://api.mmlabs.online/api/v1/apps` shows `access-control-allow-origin` and no
   `access-control-allow-credentials`; the same request from another origin shows no
   `access-control-allow-origin`.

## Signing key rotation

Tokens live `ACCESS_TOKEN_TTL_SECONDS` (default 900 s; production 43200 s, USR-13); the JWKS is cached for `max-age=300` by clients and at most 1 h by consumers
(`docs/consumers.md`).

**Planned rotation:**

1. Generate the next key (`NEXT`, as above) and derive its public key:
   `echo "$NEXT" | base64 -d | openssl pkey -pubout | base64 | tr -d '\n'`. Add that value to
   `JWT_PUBLIC_KEYS_EXTRA` and redeploy. Check that
   `https://api.mmlabs.online/.well-known/jwks.json` lists two kids. Wait at least the JWKS
   `max-age` (300 s) plus the longest consumer cache (≤ 1 h).
2. Make the next key the signer (`JWT_SIGNING_KEY` = `NEXT`), replace the extra entry with the
   **old** public key, and redeploy.
3. Wait TTL + verifier leeway (at most 60 s) + JWKS `max-age` (300 s), counted from when the **last**
   process still signing with the old key stopped (the step-2 redeploy finished), not from when
   the deploy was triggered. Production (43200 s): 43560 s, about 12 h 06 min, so wait **12.5 h**.
   With the default 900 s: about 25 minutes. Derive the wait from the deployed TTL; if the TTL
   changed during the wait window, use the largest TTL any signer ran with. Then remove the old
   public key from `JWT_PUBLIC_KEYS_EXTRA` and redeploy.

**Emergency rotation** (key leaked): delete `~/.config/org-admin-api/secrets/jwt_signing_key.b64`
on the host (or, without host access, change the deploy to regenerate it) and redeploy with no
extra key; the deploy generates a new one. Then restart or flush the JWKS cache of every consumer
(ricotdin, …): until a verifier refetches, it still trusts the leaked key. After that, live tokens
fail at verifiers; clients get a 401 from their backend and call `/token` again,
which the cookie still allows, and verifiers refetch the JWKS on the unknown `kid`. Expect about one
failed request per active client. Never keep a leaked public key in the JWKS.

**Revoking live tokens (incident):**

- **Lost or shared device:** staff session revoke (`DELETE /api/v1/users/{id}/sessions[/{session_id}]`,
  `admin:*`) signs the user out on that browser or everywhere; other accounts on a shared browser
  stay signed in. It ends that session's **admin** tokens on the next admin request (USR-14); app
  tokens stay valid until `exp` (at most `ACCESS_TOKEN_TTL_SECONDS`, 12 h in production, plus
  30 s). Session revoke is **not** a compromise response, because the password still logs in: for a suspected
  compromise use the steps below (disable the user; or, if you only revoke admin roles, hold that
  for at least TTL + 60 s; password reset before re-enabling; emergency key rotation for an
  immediate global cut).
- **Compromised consumer account:** disable the user. This stops new tokens; live tokens die at
  `exp` (at most the TTL). For an immediate global cut, do an emergency rotation and flush consumer
  JWKS caches.
- **Compromised staff account:** (1) disable the user. This is immediate and revokes every account
  session, so re-enabling no longer revives an old admin token (USR-14). (2) Reset the password
  (forgot/reset flow) and confirm the email inbox is not compromised before re-enabling. (3) If you
  only revoke the admin role (sessions left alive), do **not** re-grant it within TTL + 60 s: the
  stolen token would work again. (4) `--clear` does not end issued admin tokens. (5) If the user
  holds several admin roles, revoke all of them (any remaining `admin:*` permission keeps the
  stolen token working).
- **Scope:** use `user_id` and `jti` from the `token_issued` log lines; `account_session_id` there
  is the session for a targeted revoke-one.

**After the USR-14 deploy:** admin tokens issued before it have no `sid` and get 401 once. admin-pan
re-mints silently; curl runbook users log in again.

**TTL change (owner, after the USR-13 merge):** set `ACCESS_TOKEN_TTL_SECONDS=43200` in
`mmlabs-online/deployment`. It applies to tokens issued after the restart. Before setting it,
confirm the follow-up checks in ADR-0005 (mmlabs-auth, admin-pan, ricotdin, TuDoCuaTui).

## Migration rules

A rollback restarts the **previous image on the new schema** (it never migrates down). So every
migration must keep the previous release working:

- Expand first, contract later: add nullable columns / new tables in release N; drop or rename only in
  a later release, after nothing reads the old shape.
- No long-locking operations on large tables without a plan in the ticket.
- If a migration fails half-way, the API is not replaced; restore from the dump taken in step 4 if needed.

### Permission scope (USR-06c)

Migration `d6f03e8b2a15` adds `permissions.scope` (`app` | `org`) and the CHECK
`ck_apps_default_role_not_org_owner`. It aborts with `USR-06c: N apps have default_role_id =
org_owner_role_id` and changes nothing: fix those apps (`PATCH /api/v1/apps/{key}`) and deploy
again. The backfill only touches `org_mode = required` apps and never writes `role_permissions`:
`<app>:org:create` stays `app`, `<app>:org:invite` is `org`, a permission held by the default role
and not by the owner role is `app`, all others are `org`. After the deploy, review the result:

```sql
SELECT a.key, p.key, p.scope FROM permissions p JOIN apps a ON a.id = p.app_id WHERE a.org_mode = 'required' ORDER BY 1, 2;
```

The next member-role build (`build_default_role`, `register-app` with new permissions) narrows an
org app's `<app>:member` to `scope = app` permissions. Downgrade drops `scope`; a re-upgrade
recomputes it from the current role contents.

## One-time setup (owner)

1. **Merge the deployment-repo PR** that registers the app (adds `apps/org-admin-api/`, the
   `deploy-org-admin-api` workflow and the `org_admin` database). Merging runs `deploy-postgres`,
   which creates the role and database on the running Postgres. `deploy-org-admin-api` does nothing
   until the first release.
2. **Docker Hub:** create the repository `mingming21400/org-admin-api` (private or public).
3. **Secrets in this repo** (Settings → Secrets and variables → Actions):
   - `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` — push to `mingming21400/org-admin-api`.
   - `DEPLOY_REPO_TOKEN` — fine-grained PAT on `mmlabs-online/deployment` only: Contents read/write,
     Pull requests read/write. (The same kind of token stoktok/calechip use.)
4. **Cloudflare:** in the tunnel used by `proxy/` (Zero Trust → Networks → Tunnels → the mmlabs
   tunnel → Public hostnames), add `api.mmlabs.online` → `HTTP` → `org-admin-api:8000`.
   No Cloudflare Access application (owner decision, 2026-11-10). Since ADM-002 the admin endpoints
   need a Bearer `aud=admin` token (see "Admin access (ADM-002)").
5. Push the branch `release/0.1.0` from main, merge the release PR it opens, and check
   `https://api.mmlabs.online/healthz`.
6. **Ops workflow environment:** in `mmlabs-online/deployment` create the GitHub Environment
   `org-admin-api-ops` (required reviewer: owner; deployment branches: `main` only). The
   `ops-org-admin-api` workflow (register-app, grant-super-admin, cleanup, and set-admin-origins
   once the deployment PR adds it) waits for that approval. `create-account` is deliberately not an
   ops-workflow command: it needs a TTY for the password.

## Operations

```bash
# on the Mac
docker compose -p org-admin-api ps
docker compose -p org-admin-api logs -f --tail 100 org-admin-api
# redeploy what main pins (also rewrites the env file): Actions → deploy-org-admin-api → Run workflow (main)
# one-off psql
docker compose -p postgres -f ~/srv/postgres/compose.yml exec postgres psql -U postgres -d org_admin
```

**Access log (ADM-047).** The API's access log is uvicorn's `uvicorn.access` on stdout:
`<peer ip:port> - "<METHOD> <path> HTTP/<ver>" <status>`. The peer is cloudflared
(`--no-proxy-headers`); there is no request id, duration or body. The query string is never logged
(`app/core/access_log.py`), so an endpoint must never take an email or secret as a path segment
(path parameters are UUIDs, app keys and versions only). WebSockets are off (`--ws none`, no
WebSocket routes): an upgrade request is answered as plain HTTP and logged as an access line plus
`Unsupported upgrade request.`. Cloudflare / cloudflared still see, and may log, full URLs with
query strings (outside this repo), so clients must not put secrets in query strings (admin-pan
uses `POST /api/v1/users/search`, USR-28).

**Roll back by hand:** revert the release PR in the deployment repo and merge the revert. The deploy
runs the previous image (migrations are kept, see the rules above).

## Bootstrap the first super-admin

The first `admin:super-admin` is granted from the command line (USR-02f), never over HTTP. The CLI
`grant-super-admin` creates no users, takes no password and never marks an email verified;
`create-account` ("Create an account from the CLI", ADR-0010) is the only CLI path that does.
Re-running it is safe.

**Prerequisites:** migrations are at head (the seeded `admin` app and role exist), and
`TRUSTED_PROXY_CIDRS` is in the env file (written by the deploy, see "Required runtime
config"). Without it settings refuse to load in production and the CLI exits 1
(`error: settings could not be loaded`), like `migrate` and the API.

1. **Sign up yourself** through the public sign-up (or create the account with `create-account`),
   then **log in once** (after USR-03) to prove you control the password. Never grant to an account someone else could have registered in your
   name (pre-registration hijack).
2. **Run the ops workflow:** in `mmlabs-online/deployment`, Actions → `ops-org-admin-api` → Run
   workflow (branch `main`) → command `grant-super-admin`, `email` = your address; approve the
   `org-admin-api-ops` environment; read the output in the run summary. The email is masked in the
   log, but the input stays readable in the run's event payload by anyone with read access to the
   deployment repo, which must stay private.

   **Fallback** with a shell on the Mac, from the deployment repo checkout the deploy uses. Start
   the line with a space so zsh keeps it out of history (`setopt HIST_IGNORE_SPACE`), or run
   `fc -p` first:

   ```bash
    docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
      run --rm --no-deps migrate /app/.venv/bin/python -m app.cli grant-super-admin --email you@example.com
   ```

   This reuses the one-shot `migrate` service (only on the `db` network) with its command
   replaced. `--rm` removes the container (the email is visible in `ps`/`docker inspect` only while
   it runs); `--no-deps` leaves Postgres untouched. Required env is the same as `migrate`:
   `DATABASE_URL` (env file written by the deploy), `APP_ENV=production`, `TRUSTED_PROXY_CIDRS`.
   **Never set `DB_ECHO`** (the CLI refuses it).
3. **Check the output** (the email is masked):

   ```
   granted admin:super-admin            (or: already held admin:super-admin)
   user_id: <uuid>
   email: y***@e***.com
   created_at: <timestamp>
   email_verified: no
   check: created_at must match your own sign-up; if not, revoke this grant (docs/deploy.md)
   ```

   `created_at` must match the time of your own sign-up (or of your `create-account` run, in which
   case `email_verified: yes` is expected); otherwise `email_verified` stays `no` until you
   open the verification link (USR-04).
   If `created_at` is earlier than your sign-up, the account is not yours: revoke the grant with
   the one-off `psql` from "Operations" (`DELETE FROM role_assignments WHERE id = …`) and
   investigate.

| Exit | Meaning |
|---|---|
| 0 | granted, or already held |
| 1 | any other failure (settings, `DB_ECHO`, missing seed, database); one fixed line, no details |
| 2 | no account with this email: sign up first |
| 3 | the account is disabled; nothing granted |
| 64 | usage error (bad arguments or invalid email) |

**After USR-04 ships:** verify the email via the link in the verification email (resend from a
signed-in app if it expired). If you don't know the password, use "forgot password" in an app,
then reset it from the emailed link (USR-04b): this ends every signed-in session of the account
(its account sessions on every device) and also marks the email verified. Admin tokens end at once;
other access tokens already issued stay valid for at most `ACCESS_TOKEN_TTL_SECONDS` (default 15 min; 12 h in production).

Locally: `make grant-super-admin email=you@example.com`.

## Admin access (ADM-002)

**What changed in production:** the organizations endpoints (`/api/v1/organizations`) now answer
401 without an `Authorization: Bearer` token with audience `admin`, and 403 without the needed
`admin:*` permission (ADR-0008). Health, JWKS, the role catalog and the `/api/v1/auth/*` endpoints
are unchanged.

**Since ADM-002b** the users (`/api/v1/users`) and RBAC (`/api/v1/apps`, role assignments) admin
APIs are live in production behind the same Bearer auth. Anything on the `admin` app, `is_admin`
changes, privileged role grants/revokes and the status of staff users also need `admin:*`;
nobody can change their own privileged roles or status, and the last active super-admin cannot be
revoked or disabled (ADR-0008 amendment). `/docs` and `/openapi.json` are off in production
(`API_DOCS_ENABLED=true` re-enables them). Run the read-only audit below once before deploying
the release that contains ADM-002b.

### Pre-ADM-002b audit (read-only)

Checks what was created while the admin API flags existed (they were refused in production, so
production should show only the bootstrap super-admin, `admin` with empty or the expected
origins, and no other rows). Run it with the one-off `psql` from "Operations"; it prints user ids,
never emails, and ends with `ROLLBACK`:

```sql
BEGIN READ ONLY;
-- 1. Admin-app assignments (flag self-grants and non-bootstrap NULL granted_by)
SELECT ra.id, ra.user_id, r.key AS role, ra.granted_by, ra.created_at, ra.expires_at,
       (ra.granted_by = ra.user_id) AS self_granted, u.status, (u.email_verified_at IS NOT NULL) AS verified
FROM role_assignments ra JOIN roles r ON r.id = ra.role_id JOIN apps a ON a.id = r.app_id
JOIN users u ON u.id = ra.user_id
WHERE a.key = 'admin' ORDER BY ra.created_at;
-- 2a. Admin-app permissions outside the seed or not is_admin
SELECT p.key, p.is_admin, p.created_at FROM permissions p JOIN apps a ON a.id = p.app_id
WHERE a.key = 'admin' AND (p.is_admin = false OR p.key NOT IN (
  'admin:*','admin:organizations:read','admin:organizations:write','admin:users:read',
  'admin:users:write','admin:apps:read','admin:apps:write','admin:roles:manage','admin:roles:assign','admin:entitlements:read','admin:entitlements:write','admin:stats:read','admin:bug-reports:read','admin:bug-reports:write','admin:usage:read','admin:usage:write'));
-- 2b. Admin-app roles other than super-admin, with permissions; any non-super role holding admin:*
SELECT r.key, r.created_at, array_agg(p.key ORDER BY p.key) AS perms
FROM roles r JOIN apps a ON a.id = r.app_id
LEFT JOIN role_permissions rp ON rp.role_id = r.id LEFT JOIN permissions p ON p.id = rp.permission_id
WHERE a.key = 'admin' AND r.key <> 'admin:super-admin' GROUP BY r.key, r.created_at;
-- 3. Roles holding an is_admin permission that have assignments; default roles holding one (expect none)
SELECT a.key AS app, r.key AS role, count(DISTINCT ra.id) AS assignments,
       (a.default_role_id = r.id) AS is_default
FROM roles r JOIN apps a ON a.id = r.app_id
JOIN role_permissions rp ON rp.role_id = r.id JOIN permissions p ON p.id = rp.permission_id AND p.is_admin
LEFT JOIN role_assignments ra ON ra.role_id = r.id
GROUP BY a.key, r.key, a.default_role_id, r.id
HAVING count(ra.id) > 0 OR a.default_role_id = r.id;
-- 4. Admin app state; origins held by more than one app
SELECT key, status, join_policy, org_mode, default_role_id, origins FROM apps WHERE key = 'admin';
SELECT o AS origin, array_agg(key) AS apps FROM apps, unnest(origins) o GROUP BY o HAVING count(*) > 1;
-- 5. Disabled users still holding admin-app assignments (re-enable candidates)
SELECT u.id, r.key FROM users u JOIN role_assignments ra ON ra.user_id = u.id
JOIN roles r ON r.id = ra.role_id JOIN apps a ON a.id = r.app_id
WHERE a.key = 'admin' AND u.status = 'disabled';
ROLLBACK;
```

Anything unexpected (a self-granted or unknown admin assignment, an extra admin role or
permission, an assigned role holding an `is_admin` permission, a shared origin) is revoked or
removed by a super-admin through the API before relying on the new guards.

### USR-25 self-granted privileged assignments (read-only)

Since USR-25 nobody grants or revokes their own privileged role in any app. Earlier self-grants are
not revoked automatically; run once with the one-off `psql` above and decide per row whether another
super-admin revokes it. Prints ids only. `granted_by` is overwritten on renewal, so a row renewed
by someone else no longer shows; the audit log (`role_assignment.granted`, `actor_user_id`) is the
full history.

```sql
BEGIN READ ONLY;
-- USR-25: assignments of privileged roles whose last granter is the holder
SELECT ra.id, ra.user_id, a.key AS app, r.key AS role, ra.org_id, ra.created_at, ra.expires_at
FROM role_assignments ra JOIN roles r ON r.id = ra.role_id JOIN apps a ON a.id = r.app_id
WHERE ra.granted_by = ra.user_id
  AND (a.key = 'admin' OR a.super_admin_role_id = r.id OR EXISTS (
       SELECT 1 FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id
       WHERE rp.role_id = r.id AND p.is_admin))
ORDER BY ra.created_at;
ROLLBACK;
```

An admin token needs a registered origin on the `admin` app: the login and token calls with
`X-MM-App: admin` fail the origin check while `apps[admin].origins` is empty. Set it once with
`set-admin-origins` (see "Set admin origins (ADM-002c)"); until then the admin API is closed to
everyone (fail closed, intended).

Runbook:

1. Deploy (migrations seed the admin leaf permissions).
2. Sign up and verify your email through a registered app.
3. Grant yourself `admin:super-admin` ("Bootstrap the first super-admin").
4. Set the admin origin: `set-admin-origins --origin https://admin-portal.mmlabs.online`, first with
   `dry_run` on, then off ("Set admin origins (ADM-002c)").
5. Wait 60 s (the API reloads app origins within 60 s).
6. Log in, get a token and call the admin API in one POSIX `sh` subshell (needs `python3` and
   curl ≥ 7.55 for `-H @file`). Paste it into `sh` (or `dash`), not `bash -i`, and put your admin
   calls in the marked section:

   ```sh
   (
     set -eu
     umask 077
     api=https://api.mmlabs.online/api/v1
     jar= body= hdr=
     trap 'rc=$?; set +e; trap "" HUP INT TERM; stty echo 2>/dev/null || true; for f in "$hdr" "$body"; do if [ -n "$f" ]; then rm -f -- "$f"; fi; done; if [ -n "$jar" ] && [ -s "$jar" ]; then curl -sS --max-time 10 -o /dev/null -b "$jar" -X POST "$api/auth/logout" -H "Origin: https://admin-portal.mmlabs.online" -H "X-MM-App: admin" -H "Content-Type: application/json" -d "{\"all\":true}"; fi; if [ -n "$jar" ]; then rm -f -- "$jar"; fi; exit $rc' EXIT
     trap 'exit 130' HUP INT TERM
     jar=$(mktemp)
     body=$(mktemp)
     hdr=$(mktemp)
     printf 'email: '; IFS= read -r email
     printf 'password: '; stty -echo 2>/dev/null || true; IFS= read -r pw; stty echo 2>/dev/null || true; printf '\n'
     printf '%s\n%s\n' "$email" "$pw" | python3 -c 'import json,sys;e,p=sys.stdin.read().split("\n")[:2];print(json.dumps({"email":e,"password":p}))' > "$body"
     pw=
     acct=$(curl -fsS -c "$jar" -X POST "$api/auth/login" -H 'Origin: https://admin-portal.mmlabs.online' -H 'X-MM-App: admin' -H 'Content-Type: application/json' -d @"$body" | python3 -c 'import json,sys;print(json.load(sys.stdin)["account_id"])')
     : > "$body"
     curl -fsS -b "$jar" -c "$jar" -X POST "$api/auth/token" -H 'Origin: https://admin-portal.mmlabs.online' -H 'X-MM-App: admin' -H 'Content-Type: application/json' -d "{\"audience\":\"admin\",\"account_id\":\"$acct\"}" | python3 -c 'import json,sys;print("Authorization: Bearer "+json.load(sys.stdin)["access_token"])' > "$hdr"
     # --- admin calls (the token only via -H @"$hdr") ---
     curl -fsS -H @"$hdr" "$api/users?limit=5"
     # ---
   )
   ```

   - The password is read with echo off and reaches curl only through the 0600 body file
     (`printf` is a builtin, so it never appears in `ps`); python3 builds the JSON, so any
     character is safe.
   - The access token goes from the token response straight into the 0600 header file. It never
     enters argv, a shell variable, shell history or stdout.
   - The `EXIT` trap runs on any exit, Ctrl-C or SSH drop included (it ignores further signals
     while it runs): it restores echo if there is a tty, deletes the header and body files, logs
     out (`{"all": true}`, revoking the device session, at most 10 s) if a session cookie
     exists, deletes the jar file, and keeps the exit status.
   - Logout ends the admin token: its next request is 401 (USR-14).
   - After 3 failed logins for the email, Turnstile is required (`turnstile_token`) and curl
     cannot pass it: get the password right, or wait for the backoff to expire.
7. Every admin call goes inside the marked section with `-H @"$hdr"`. Tokens last
   `ACCESS_TOKEN_TTL_SECONDS` (default 15 min; 12 h in production); disabling a user, revoking a role, logout, password reset and session revoke apply on the
   next request.

The `Origin` check is CSRF protection, not authentication: the password, the verified email and the
`admin:*` permission are what protect the admin API. The admin UI (`admin-pan`,
`https://admin-portal.mmlabs.online`) is the browser path; operators without it use this curl
runbook. The browser console is not a supported path.

## App credentials (USR-05a)

An app pushes its permission manifest with a per-app credential (ADR-0016, route `PUT /api/v1/apps/{key}/manifest`, USR-05b).
Staff issue, list and revoke credentials through the admin API. Issuing needs `admin:*` on top of
`admin:apps:write`; at most **2 active** credentials per (app, scope); disabled apps get none, and the `admin` app
(org-admin-api) may only get `releases` keys. Run these calls inside the marked section of the "Admin access" subshell (token only via
`-H @"$hdr"`). The credential value is shown **once**: write it straight to a 0600 file, never to
stdout, argv, a log or an issue. The `key_id` is safe to share.

Issue (inside the subshell, `umask 077` is already set; no unchecked pipeline, so a failed call
never leaves an empty secret file behind):

```sh
resp=$(mktemp); cred=$(mktemp)
if curl -fsS -X POST -H @"$hdr" "$api/apps/<key>/credentials" -o "$resp" \
   && python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["credential"]);print("key_id: "+d["key_id"],file=sys.stderr)' < "$resp" > "$cred" \
   && [ -s "$cred" ]; then
  rm -f -- "$resp"
else
  rm -f -- "$resp" "$cred"
  echo "issue failed: list credentials and revoke any key_id you do not hold" >&2
  exit 1
fi
# copy the file's content into the deployment repo's GitHub Environment secret
# (environment limited to `main`, required reviewer), then:
rm -f -- "$cred"
```

If the value is lost before it is stored (file deleted, wrong secret pasted), revoke that `key_id`
at once; it counts toward the 2-active limit.

List (metadata only, newest first; revoked ones stay with `active: false`):

```sh
curl -fsS -H @"$hdr" "$api/apps/<key>/credentials"
```

- **Release-log key (ADM-037):** the issue call takes an optional body `{"scope": "releases"}`
  (default `manifest`; add `-H "Content-Type: application/json" -d '{"scope":"releases"}'` to the
  curl above) for a key that lets the app repo write its release record. Store it as the
  Environment secret `MMLABS_RELEASE_CREDENTIAL` in the app repo (environment limited to the release
  branch). Rotation and revocation work as below. Guide: [release-log.md](release-log.md).
- **Rotation:** issue the second credential, update the secret, deploy once, then revoke the old
  one (find its `id` by `key_id` in the list): `curl -fsS -X DELETE -H @"$hdr" "$api/apps/<key>/credentials/<id>"`.
- **Leak:** revoke at once (`DELETE` as above; revoking twice is a no-op), then issue a new one.
  Revocation is immediate.
- The manifest route is limited per IP: `APP_MANIFEST_RATE_LIMIT` / `APP_MANIFEST_RATE_WINDOW_SECONDS`
  (optional, default 30 per 60 s). How the app pushes its manifest:
  [auth-integration.md](auth-integration.md).
- Issue, refusals and revocations are audited (`app_credential.issued`, `app_credential.revoked`);
  no secret or hash is stored in the audit log.

## Deployer credential (ADM-035)

The release deployment report (ADM-036) is sent by the deployment repo with a **deployer credential**
`mmdk_<key_id>_<secret>` (ADR-0021 §2). It is not bound to an app. Staff issue, list and revoke it
through the admin API; all three calls need `admin:*`. At most **2 active** keys. The only route that
accepts it is `PUT /api/v1/apps/{key}/releases/{environment}/{version}/deployment` with body
`{"status": "deployed"|"failed", "deployed_at": ..., "deploy_run_url": ...}`; in CI a 4xx/429 answer
is warning-only (copy-paste steps: [release-log.md](release-log.md)). Run the calls inside the marked section of
the "Admin access" subshell (token only via `-H @"$hdr"`). The value is shown **once**
(`Cache-Control: no-store`): write it straight to a 0600 file, never to stdout, argv, a log or an issue.

Issue (same safe pattern as app credentials):

```sh
resp=$(mktemp); cred=$(mktemp)
if curl -fsS -X POST -H @"$hdr" "$api/deployer-credentials" -o "$resp" \
   && python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["credential"]);print("key_id: "+d["key_id"],file=sys.stderr)' < "$resp" > "$cred" \
   && [ -s "$cred" ]; then
  rm -f -- "$resp"
else
  rm -f -- "$resp" "$cred"
  echo "issue failed: list credentials and revoke any key_id you do not hold" >&2
  exit 1
fi
# store the file's content as the GitHub Environment secret MMLABS_DEPLOYER_CREDENTIAL
# in `mmlabs-online/deployment`, then:
rm -f -- "$cred"
```

List (metadata only, newest first; revoked keys stay with `active: false`; `last_used_at` shows use):

```sh
curl -fsS -H @"$hdr" "$api/deployer-credentials"
```

- **Rotation:** issue the second key, update the secret, run one deploy, confirm `last_used_at`
  moved on the new `key_id`, then revoke the old one:
  `curl -fsS -X DELETE -H @"$hdr" "$api/deployer-credentials/<id>"`.
- **Leak:** revoke first (immediate; revoking twice is a no-op), then issue a new one.
- A lost value still counts toward the limit of 2 until you revoke its `key_id`.
- Issue and revoke are audited (`deployer_credential.issued`, `deployer_credential.revoked`); no
  secret or hash is stored in the audit log.
- `last_used_at` is written in the request's transaction, so a request that later fails rolls it back.

## Set admin origins (ADM-002c)

The `admin` app's browser origins are set only from the CLI, through `AppService.set_admin_origins`
(`register-app` refuses the `admin` app). Nothing else on `admin` changes.

**Prerequisites:** a release containing ADM-002c is deployed; the `org-admin-api-ops` environment
exists (One-time setup, step 6).

1. In `mmlabs-online/deployment`: Actions → `ops-org-admin-api` → Run workflow (branch `main`) →
   command `set-admin-origins`, input `origins` (or `clear`), `dry_run` (default on). The workflow
   input is added by a separate deployment-repo PR; until it merges, use the fallback below.
2. Approve the `org-admin-api-ops` environment; read the output in the run summary.
3. Always run with `dry_run` on first and check the `+` / `-` lines, then run again with `dry_run`
   off.

**Fallback** with a shell on the Mac (same command the workflow runs):

```bash
docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
  run --rm --no-deps migrate /app/.venv/bin/python -m app.cli set-admin-origins \
  --origin https://admin-portal.mmlabs.online --dry-run
```

Locally: `make set-admin-origins ARGS='--origin https://admin-portal.mmlabs.online'`.

Expected output (first real run; a dry run adds the `dry-run: …` line, a re-run prints
`unchanged app admin` and no change lines):

```
updated app admin
join_policy: closed
status: active
origins: https://admin-portal.mmlabs.online
+ origin https://admin-portal.mmlabs.online
note: the API applies origin changes within 60 s
dry-run: rolled back, nothing was saved      (only with dry_run)
```

**Semantics:**

- Origins **replace** the stored set; the same set in another order (or another spelling that
  normalises equal) is `unchanged` and writes nothing.
- At most **2** distinct origins (for a rename or migration overlap). Each must follow D19; the apex
  `https://mmlabs.online` is refused (use a dedicated host). Loopback is refused in
  staging/production.
- An origin belongs to one app: an origin held by any other app (any status) is refused.
- Only `origins` changes. `status`, `join_policy`, `org_mode`, the default role and the admin
  roles never change. If the admin row is missing or has drifted from its seed (not `active`,
  `closed`, `none` with no default role), the command refuses and repairs nothing (exit 1).
  Exception: `--clear` skips the drift check (break-glass must work on a drifted row); it still
  refuses a missing row and changes only origins (ADM-002d).
- The API applies origin changes within 60 s (CORS cache).
- The CLI writes a `system:cli` audit row (ADM-004); the workflow run (actor, time, inputs,
  summary) stays the operator trail.

| Exit | Meaning |
|---|---|
| 0 | updated or unchanged (also a dry run) |
| 1 | settings, `DB_ECHO`, admin app missing or drifted, origin held by another app, concurrent change, database; one fixed line, no details |
| 64 | usage or validation error (bad origin, apex, more than 2, loopback in staging/production, `--clear` with `--origin`) |

**Break-glass `--clear`:** empties the admin origins, also on a drifted admin row (only a missing
row is refused). No new admin token can be obtained after at
most 60 s; tokens already issued stay valid up to `ACCESS_TOKEN_TTL_SECONDS` (default 15 min; 12 h in production). To cut them
sooner, revoke the role or disable the user (reloaded on every request, ADR-0008 §3).

**Host policy:** `https://admin-portal.mmlabs.online` is the admin UI host (`admin-pan`, ADR-0011)
and the only production entry in `apps[admin].origins`. Its DNS record and tunnel route point only
at `admin-pan`, never at another service or user content. Check them whenever DNS or tunnel routes
change: whoever serves pages on an admin origin can drive the admin login and token flow (subdomain
takeover = admin compromise).

`admin.mmlabs.online` is **not used** (owner, 2026-11-16). It must have no DNS record (also not
through a wildcard `*.mmlabs.online`; check with `dig +short admin.mmlabs.online`, which must print
nothing) and no tunnel ingress rule (the final catch-all rule must be `service: http_status:404`).
It must not appear in any app's `origins` or in `TURNSTILE_ALLOWED_HOSTNAMES`. Reusing it needs an
owner decision.
One-off clean-up: run
`set-admin-origins --origin https://admin-portal.mmlabs.online` (replace semantics) as a dry run
first, always. If it shows the `- origin https://admin.mmlabs.online` line, run it for real, then
wait 60 s. Admin tokens already issued stay valid up to `ACCESS_TOKEN_TTL_SECONDS` (default 15 min; 12 h in production; see `--clear` above).

## Register an app (USR-07)

A consuming app (key, name, browser origins, join policy, org mode, `<key>:member` role) is
registered from the CLI (the documented path; the RBAC admin API can do the same with a Bearer
token). Rules live in
`AppService.register`; the CLI only parses and prints.

**Prerequisites:** a release containing USR-07 is deployed; the `org-admin-api-ops` environment
exists (One-time setup, step 6).

1. In `mmlabs-online/deployment`: Actions → `ops-org-admin-api` → Run workflow (branch `main`) →
   command `register-app`, inputs `key`, `name`, `origins` (comma- or space-separated), optional
   `permissions`, `join_policy` / `org_mode` (`keep` = not passed), `dry_run` (default on).
2. Approve the `org-admin-api-ops` environment; read the output in the run summary.
3. Always run with `dry_run` on first and check the `+` / `-` lines (a `- origin` line removes an
   origin), then run again with `dry_run` off.

`--permission` adds `scope = app` permissions (they go into the member role). `--org-permission`
(`org_mode = required` apps only; repeatable) adds `scope = org` permissions, which never reach
the member role (USR-06c, ADR-0015); the output shows `+ org permission <k>`. All refusals leave
nothing saved: exit 64 `reserved_scope` (`<key>:org:create` is always `--permission`,
`<key>:org:invite` always `--org-permission`), `scope_conflict` (a key in both flags),
`org_mode_required`; exit 1 `scope_mismatch` (the key is stored with the other scope; change it
through the admin API) and `member_is_org_owner`. The `ops-org-admin-api` workflow input for
`--org-permission` lives in `mmlabs-online/deployment` (follow-up).

**Worked example: ricotdin** (owner, 2026-11-12: separate app keys, so staging tokens are never
valid on the prod backend; both `open`, `none`; no permissions yet):

| Input | ricotdin | ricotdin-staging |
|---|---|---|
| `key` | `ricotdin` | `ricotdin-staging` |
| `name` | `Ricotdin` | `Ricotdin Staging` |
| `origins` | `https://ricotdin.mmlabs.online` | `https://ricotdin-staging.mmlabs.online` |
| `join_policy` / `org_mode` | `open` / `none` | `open` / `none` |

Expected output (first real run; a dry run adds the `dry-run: …` line, a re-run prints
`unchanged app …` and no change lines):

```
created app ricotdin
name: Ricotdin
join_policy: open
org_mode: none
origins: https://ricotdin.mmlabs.online
member role: ricotdin:member = (none)
+ origin https://ricotdin.mmlabs.online
note: the API applies origin changes within 60 s
dry-run: rolled back, nothing was saved      (only with dry_run)
```

The member role starts empty, so ricotdin tokens carry `roles: ["ricotdin:member"]` and no
permissions. Add ricotdin's permission keys later by re-running with `permissions` (e.g.
`ricotdin:app:use`).

**Semantics:**

- Origins **replace** the stored set (at least one); same set in another order is unchanged.
- `join_policy` / `org_mode` change only when passed; `org_mode` of an existing app is never
  changed (exit 1).
- Permissions are only **added**, always `is_admin=false`; `<key>:*`, another app's prefix and an
  existing `is_admin` permission are refused. Adding one rebuilds `<key>:member` from all
  non-admin permissions, which drops permissions removed from it by hand (D9). A re-run without
  a new permission never touches the member role.
- `status` and the default role of an existing app never change: a NULL default role stays NULL
  (join then answers `join_unavailable`); only app creation sets `<key>:member` as the default.
  A **disabled** app is refused (exit 3). The `admin` app is refused.
- An origin belongs to one app (any status, `admin` included); loopback origins are refused in
  staging/production.
- The API applies origin changes within 60 s (CORS cache). Separate app keys mean separate token
  audiences.
- The CLI writes a `system:cli` audit row (ADM-004); the workflow run (actor, time, inputs,
  summary) stays the operator trail.

| Exit | Meaning |
|---|---|
| 0 | created, updated or unchanged (also a dry run) |
| 1 | settings, `DB_ECHO`, origin held by another app, `org_mode` change, `is_admin` permission, concurrent change, database; one fixed line, no details |
| 3 | the app is disabled; nothing changed |
| 64 | usage or validation error (bad key, name, origin or permission; `admin`; loopback in staging/production) |

**Fallback** with a shell on the Mac (same command the workflow runs):

```bash
docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
  run --rm --no-deps migrate /app/.venv/bin/python -m app.cli register-app \
  --key ricotdin --name Ricotdin --origin https://ricotdin.mmlabs.online --join-policy open --org-mode none --dry-run
```

Locally: `make register-app ARGS='--key ricotdin --name Ricotdin --origin https://ricotdin.mmlabs.online'`.

## Create an account from the CLI (bootstrap only)

`create-account` (USR-09, [ADR-0010](adr/0010-operator-vouched-verified-email.md)) creates one
account whose email is marked verified by the operator, so the first user of a new app can log in
before the app serves `/verify-email`. It never touches an existing account, and `--join` gives
only the app's default role under the same guards as the join endpoint.

**Prerequisites:** same as `grant-super-admin`, plus the app registered with `register-app`
(join policy `open`) when `--join` is used.

Run it from a shell with a TTY. **No `-T`**; use `ssh -t` if remote. Start the line with a space
(or run `fc -p` first). **Never set `DB_ECHO`.**

```bash
 docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
  run --rm --no-deps migrate /app/.venv/bin/python -m app.cli create-account --email you@example.com --join tudocuatui
```

Prompts, in order: retype the email, password, repeat password. Check the address before pressing
Enter. The password is never read from argv, env or a workflow input.

```
created account
user_id: <uuid>
email: y***@e***.com
joined: tudocuatui            (or: -)
```

| Exit | Meaning |
|---|---|
| 0 | created |
| 1 | any refusal or failure (no TTY, mismatch, weak password, existing email, unknown or closed app, database); one fixed line |
| 64 | usage error (bad arguments, `--password`, invalid email) |

After the run: log in once at the target app with the new password; check `user_id` before copying
it into `TUDO_OWNER_SUB`. The command writes `system:cli` audit rows (`user.created`, plus
`app.joined` with `--join`; ADM-004, no email or password in them). They do not name the
operator, so note who ran it and when in the deployment repo.

`create-account` is **not** an `ops-org-admin-api` command and must never be added there.

Locally: `uv run python -m app.cli create-account --email you@example.com [--join <app_key>]`.

## Audit log (ADM-004)

- `audit_log` is append-only: a trigger (`audit_log_immutable()`) refuses UPDATE, DELETE and
  TRUNCATE for every role, the owner included; only DDL defeats it (ADR-0009). Since ADM-004c
  the only exception is the operator purge of rows older than 90 days (below). Since ADM-004d the
  DB also stamps `occurred_at := now()` on every INSERT (no backdated rows) and refuses to delete
  `audit_log.purged` rows even under the purge latch.
- **Never downgrade production past revision `e91b6c3d58a2`, `c3f1a9d27b60` or `af3eb84d2d5e`**:
  the first drops the purge-trail and insert-stamp guards (allowed in dev/test only); the second
  drops the table and destroys the log (its `downgrade()` refuses offline and while any row
  exists); the third drops `outcome`, so failure and denied rows would read as successes (its
  `downgrade()` refuses offline and while such rows exist). `d7e4b2a91c3f`'s own downgrade only
  restores the stricter function, but reaching it passes through `e91b6c3d58a2`.
- **Restore** audit data only as a full restore into an empty database: pg_dump creates triggers
  after the data, so timestamps survive (the deployment repo's `RESTORE.md` already does
  `DROP DATABASE` + full `pg_restore`). A data-only restore into a migrated schema must be
  `pg_restore --data-only --disable-triggers` run as superuser; otherwise the insert trigger
  rewrites every `occurred_at` to the restore time. Never set `session_replication_role` on the
  live database.
- Read it with `GET /api/v1/audit-logs` (`admin:audit:read`, held only through `admin:*`).
  Every response carries `X-Request-ID`, a UUID4 generated per request; the same id is stored on
  the audit row. An inbound `X-Request-ID` is ignored. Rows written before ADM-002d may hold a
  client-chosen id (correlation only, not evidence).
- Since ADM-004b each row has `outcome` (`success|failure|denied`; filter `?outcome=`). Failed
  logins (`auth.login_failed`, anonymous actor, no email) and denied privileged attempts
  (`outcome=denied`) are recorded, plus logins, logouts, device-session reuse, password resets and
  email verifications. An audit write failure on a failure path is logged as
  `audit_write_failed action=<a> outcome=<o> error=<ExceptionClass>` and the intended 401/403/409
  is still returned.
- Follow-up (deployment repo): run the API as a DB role with only INSERT/SELECT on `audit_log`,
  separate from the migration owner.
- Future audit DDL on a large table: `ADD CONSTRAINT ... NOT VALID` then `VALIDATE CONSTRAINT`,
  and `CREATE INDEX CONCURRENTLY` (outside a transaction), so writes are not blocked.

## Audit purge (ADM-004c)

`python -m app.cli audit-purge --older-than-days <N> [--dry-run]` deletes audit rows older than
N days. Policy default: **365 d** (owner decision pending spec Q6 / Decree 13/2023). The CLI
accepts 90–3650 (ASCII digits only); the trigger refuses any row 90 days old or newer whatever the
CLI does (hard-coded floor, not configurable).

- The cutoff (`now() - N days`, database clock) is computed once and reused by every batch.
  Batches of 1000 (`FOR UPDATE SKIP LOCKED`, `lock_timeout` 2 s, one commit per batch); each batch
  that deletes rows writes one `audit_log.purged` row (`system:cli`,
  `{cutoff, older_than_days, deleted}`) in the same transaction. `audit_log.purged` rows are never
  purged (the purge trail is kept forever; enforced by the trigger since ADM-004d).
- A run that deletes nothing writes no row: **keep the workflow run summary** as the operator
  trail.
- A dry run only counts, in a READ ONLY transaction; it never sets the purge latch.
- The `audit.allow_purge` setting is a safety latch, not access control: any DB role can set it
  (`SET`, `SET LOCAL`, or `options=-c` in a DSN). The 90-day floor is the real protection until
  the runtime and migration roles are split (follow-up above).
- Never put `-c audit.allow_purge=on` (or any `options`) in `DATABASE_URL`: every API transaction
  would carry the latch.
- Purged rows remain in database backups until the backup retention expires (whether Decree 13
  requires erasing them from backups is an open owner question).
- After a large first purge, run `VACUUM (ANALYZE) audit_log`; autovacuum handles later runs.

1. In `mmlabs-online/deployment`: Actions → `ops-org-admin-api` → Run workflow (branch `main`) →
   command `audit-purge`, `older_than_days` 365 (or 180/90), `dry_run` on first (available once the
   deployment PR that adds the `audit-purge` choice is merged). It is never scheduled.
2. Approve the `org-admin-api-ops` environment; read the count in the run summary, then run again
   with `dry_run` off.

Output (counts and cutoff only; a dry run says `would delete` and adds
`dry-run: nothing was deleted`):

```
audit_log: deleted <n> (older than <N> d, cutoff <iso timestamp>)
```

| Exit | Meaning |
|---|---|
| 0 | done (also a dry run) |
| 1 | settings, `DB_ECHO`, database; one fixed line. Batches already committed stay deleted with their summary rows; running again is safe |
| 64 | usage error (missing or invalid `--older-than-days`, outside 90–3650, unknown flag) |

**Fallback** with a shell on the Mac (same command the workflow runs):

```bash
docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
  run --rm --no-deps migrate /app/.venv/bin/python -m app.cli audit-purge --older-than-days 365 --dry-run
```

## Retention cleanup (USR-04d, USR-15)

`python -m app.cli cleanup [--dry-run]` deletes:

- `email_send_log` rows older than **48 h** (the per-email window only reads the last 24 h);
- `email_tokens` rows older than **7 d** that are **used or expired** (the global daily cap counts
  the tokens of the last 24 h);
- decided `join_requests` (approved, rejected, cancelled) older than **`JOIN_REQUEST_RETENTION_DAYS`**
  (default 180, must cover `JOIN_REJECT_COOLDOWN_SECONDS`). Rejections inside the cooldown are
  kept, pending rows are never deleted, and each deleting batch writes one
  `join_request_retention.purged` audit summary. Raising the cooldown later cannot revive purged
  rejections.

Both ages have a 24 h floor in code, so a change can never break the limits. Deletes run in
batches of 1000 (`FOR UPDATE SKIP LOCKED`, `lock_timeout` 2 s, one commit per batch); the job
takes no lock on `users` and never waits on live requests. Recommended cadence: **weekly**
(volume is bounded by `EMAIL_DAILY_CAP`).

1. In `mmlabs-online/deployment`: Actions → `ops-org-admin-api` → Run workflow (branch `main`) →
   command `cleanup`, with `dry_run` on first (available once the deployment PR that adds the
   `cleanup` choice is merged).
2. Approve the `org-admin-api-ops` environment; read the counts in the run summary, then run
   again with `dry_run` off.

Output (counts only; a dry run says `would delete` and adds `dry-run: nothing was deleted`):

```
email_send_log: deleted <n> (older than 48 h)
email_tokens: deleted <n> (used or expired, older than 7 d)
join_requests: deleted <n> (decided, older than <N> d)
```

| Exit | Meaning |
|---|---|
| 0 | done (also a dry run) |
| 1 | settings, `DB_ECHO`, database; one fixed line. Batches already committed stay deleted; running again is safe |
| 64 | usage error (only `--dry-run` is accepted) |

**Fallback** with a shell on the Mac (same command the workflow runs):

```bash
docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
  run --rm --no-deps migrate /app/.venv/bin/python -m app.cli cleanup --dry-run
```

Locally: `make cleanup ARGS=--dry-run`.

A scheduled run (a separate `schedule:` workflow that can run only `cleanup`, in its own
environment without a required reviewer, since the ops approval gate would block a cron run) is
an open owner decision.

## Usage event purge (ADM-045)

Per-use usage events (`usage_events`) are kept 90 days (spec §5.14, OQ69); per-period totals
(`usage_counters`) are kept indefinitely and are never touched. The CLI is a **dry run by
default**:

```bash
python -m app.cli usage-events-purge          # counts only, nothing is written
python -m app.cli usage-events-purge --apply  # deletes, in batches of 1000
```

- Retention is `USAGE_EVENT_RETENTION_DAYS` (default 90, minimum 90, and at least
  `USAGE_ADJUST_WINDOW_SECONDS`). There is no command-line override.
- Output is one line: `usage_events: deleted|would delete <n> (older than <N> d, cutoff <iso>)`,
  plus `dry-run: nothing was deleted` on a dry run. Counts only: no keys, user ids or emails.
- Each deleting batch commits with a `usage_events.purged` audit row (cutoff, retention days,
  count). Rows locked by a live transaction are skipped; run again to catch them.
- Exit codes: 0 done; 1 a fixed error line (batches already committed stay deleted; running again
  is safe); 64 usage error.
- A consume replayed with a purged idempotency key counts as a new consume (ADR-0022), and settle
  or refund on a purged key returns 404 `usage_event_not_found`.
- After a large first purge run `VACUUM (ANALYZE) usage_events` (never `VACUUM FULL`).

The `usage-events-purge` choice must be added to the `ops-org-admin-api` workflow in
`mmlabs-online/deployment` (owner). Run it in production with a dry run first, then `--apply`.
**Fallback** with a shell on the Mac:

```bash
docker compose -p org-admin-api -f apps/org-admin-api/compose.yml --env-file apps/org-admin-api/release.env \
  run --rm --no-deps migrate /app/.venv/bin/python -m app.cli usage-events-purge
```

Locally: `make usage-events-purge ARGS=--apply`. Scheduling it (cron or a scheduled workflow) is
an open owner decision.

## Bug-report retention purge (ADM-031)

Spec §5.12 Retention: a screenshot is deleted in Drive for good **90 days after its report was
marked done** (`handled_at`; a reopen clears it, so the clock restarts at the next done), and a
report is deleted **365 days after creation**, open or done, together with any remaining files.
Rows of deleted files stay, with a deleted marker, until their report is deleted. Reports of a
disabled reporter follow the same rules. The CLI is a **dry run by default**:

```bash
python -m app.cli bug-reports-purge          # counts only, nothing is written, no Drive call
python -m app.cli bug-reports-purge --apply  # deletes files in Drive, marks rows, deletes reports
```

- The ages are constants (90 and 365 days), with no command-line override. `cleanup` is unchanged.
- Dry run: `bug_report_attachments: would delete <n> (...)`, `bug_reports: would delete <n> (...)`,
  then `dry-run: nothing was deleted`. `--apply` prints `deleted`, `failed` (Drive refused the
  file), `pending` (not attempted: Drive off or the run stopped), `skipped` (the report was locked
  or reopened meanwhile; not an error) and `kept` (reports past 365 days still present because a
  file is live), plus `drive errors: <code>=<n>` when there were any. Counts and Drive error
  codes only: no content, Drive ids, report ids or emails.
- Per file, one short transaction: lock the report, delete the file in Drive, mark the row, write
  a `bug_report_attachments.purged` audit row (counts only). A crash between the Drive delete and
  the mark is healed by the next run (Drive answers 404, which counts as deleted). Each batch of
  reports commits with a `bug_reports.purged` row. A report with a live file is never deleted.
- The run stops its file phase at once on `auth_failed` or `not_configured`, and after 3 failures
  in a row that are `unavailable` or `rate_limited`; the report phase still runs. Without the
  `GOOGLE_DRIVE_*` keys, reports with no live file are still purged and the rest is `pending`.
- Exit codes: 0 done (also a dry run); 1 a fixed error line, or `failed` + `pending` above 0
  (running again is safe; files already deleted stay deleted); 64 usage error.
- **Schedule: weekly, the sweep first, then the purge** (the sweep's overlap check then still has
  live files to match). Run where both Google and Postgres are reachable, as for the sweep: the
  running API container (`docker exec org-admin-api /app/.venv/bin/python -m app.cli
  bug-reports-purge`). Dry run first, check the counts, then `--apply`. Nothing is due before
  about 90 days after the first done report with an image.
- **After a database restore**, run a dry run and compare before `--apply`: a report reopened
  after the dump looks done and would lose its files.
- Never use production `GOOGLE_DRIVE_*` values with a cloned database. Before changing the Google
  account or OAuth client, decide about the old files: a Drive 404 counts as already deleted, so
  a run against another account would mark every row deleted while the images stay in the old one.
- Purged text can still be in database backups until they expire.
- If a purge leaves orphan files and every live file was purged, the sweep's `--apply` refuses
  (no overlap with a row) until a new upload is older than its grace period.

The `bug-reports-purge` choice must be added to the `ops-org-admin-api` workflow in
`mmlabs-online/deployment` (owner), and a schedule decided (open, as for `cleanup`).

## Attachments — Google Drive (ADM-027)

Bug-report screenshots are stored in Google Drive (spec §5.12, ADR-0018): Drive v3 over plain
HTTP, OAuth scope `drive.file`. This ticket adds the client only; the upload route comes with
ADM-030. **Optional: none of the four keys set = attachments off** (reports are still accepted as
text). **A partial set = the API, `migrate` and the CLI refuse to start**; the error names the
keys, never the values.

| Key | Secret | Notes |
|---|---|---|
| `GOOGLE_DRIVE_CLIENT_ID` | no (keep out of git) | OAuth client id, ends in `.apps.googleusercontent.com`. |
| `GOOGLE_DRIVE_CLIENT_SECRET` | **yes** | OAuth client secret. |
| `GOOGLE_DRIVE_REFRESH_TOKEN` | **yes** | Long-lived refresh token of the Google account that owns the files. |
| `GOOGLE_DRIVE_ROOT_FOLDER_ID` | **yes** | This API's own root folder (not TuDoCuaTui's). Files go in `<root>/<app key>/<attachment id>`. |

### Deploy prerequisites (owner, PR in `mmlabs-online/deployment`)

Like the TuDoCuaTui keys (D28), the deployment repo holds GitHub secrets named
`ORG_ADMIN_GOOGLE_DRIVE_CLIENT_ID`, `ORG_ADMIN_GOOGLE_DRIVE_CLIENT_SECRET`,
`ORG_ADMIN_GOOGLE_DRIVE_REFRESH_TOKEN` and `ORG_ADMIN_GOOGLE_DRIVE_ROOT_FOLDER_ID`. The `envfile`
step writes them **unprefixed** (`printf 'GOOGLE_DRIVE_CLIENT_ID=%s\n' "$…"`) after a charset
check, so a newline cannot inject lines (same rules as the API's startup gate: client id
`[A-Za-z0-9.-]+\.apps\.googleusercontent\.com`, secret and token printable ASCII without spaces,
folder id `[A-Za-z0-9_-]{10,128}`). Write all four or none. A value set by hand on the Mac is lost
on the next deploy.

Until 2026-12-02 the `envfile` step did not write these keys at all, so production always ran with
attachments off (every upload answered 503 `attachment_storage_unavailable`, `retryable: false`).
The wiring is on `mmlabs-online/deployment` branch `claude/cool-curie-lxye91`; merge it before
setting the secrets. Secrets in the GitHub Environment `org-admin-api` or the repository both work.

### One-time setup (owner)

1. In the Google account TuDoCuaTui uses, create a **new Google Cloud project** (not TuDoCuaTui's)
   and an OAuth client in it (Desktop or Web). `drive.file` access is most likely scoped to the
   Cloud project, so a separate project keeps TuDoCuaTui's files out of reach.
2. **Publish the OAuth consent screen** ("In production"). In "Testing" the refresh token expires
   after 7 days.
3. Mint a refresh token with the OAuth Playground using your own client (gear icon, "Use your own
   OAuth credentials"), scope `https://www.googleapis.com/auth/drive.file`, signed in as the
   account that owns the files.
4. Create the root folder with this client (`drive.file` cannot see a folder made by hand):
   `uv run python -m app.cli attachments-init-root`. It asks for the client id, secret and refresh
   token (hidden input, TTY only, nothing is stored) and prints `root_folder_id: <id>`. This is
   the only command that prints a Drive id.
5. Store the four values as the deployment secrets above and redeploy.
6. Check the API log for `attachment_store=drive`. In staging/production a disabled store logs
   `attachment_store=disabled` at WARNING.

### Refresh-token rotation (owner)

1. Mint a new refresh token (steps 2-3 above, same client).
2. Update `ORG_ADMIN_GOOGLE_DRIVE_REFRESH_TOKEN` in the deployment repo and redeploy.
3. Confirm: the log shows `attachment_store=drive`, and `python -m app.cli attachments-sweep`
   (dry run, needs Postgres as well as Google) exits 0.
4. Revoke the old token: Google Account → Security → Third-party access, or
   `https://oauth2.googleapis.com/revoke`.

**Leak response:** revoke the token (or the client secret) first, then rotate. Meanwhile
attachments are off and reports still flow as text.

**Log meaning.** `drive_auth_failed status=<400|401>` means Google refused the refresh token or
client: it was revoked, expired (consent screen in "Testing") or mistyped. Other lines
(`drive_request_failed op=… code=…`) carry only a fixed operation, a code and a status, never a
URL, file id or Google text. Drive shares its storage quota with the account's Gmail and Photos
and with TuDoCuaTui; `quota_exceeded` means that quota is full.

### Sweep of untracked files

A create that Drive accepted but whose database row was not written leaves an orphan file; Drive
creates are never retried, so the sweep is the consistency mechanism.

`python -m app.cli attachments-sweep [--apply] [--grace-hours <24-8760>] [--max-deletes <1-10000>]`

- Dry run by default: prints `would delete attachment <uuid> app <key> age <h> h` per candidate
  and `dry-run: nothing was deleted`. Never prints Drive ids.
- Candidates: files this API created (marker in `appProperties`, under its own root) that are
  older than the grace period (default 48 h, floor 24 h) and that no attachment row references.
  A file is referenced by a row with the same Drive file id whose `file_deleted_at` is not set.
  Files with unreadable properties are skipped.
- References are always checked, also on a dry run, so the command needs Postgres and Google. If
  the database cannot be reached it exits 1 with `the reference check failed`.
- A printed attachment id can also belong to a live row: the file is then a duplicate (same
  attachment id, other Drive file) and the tracked image is safe.
- A line `note: <n> files kept: their attachment id does not match the row` counts files that a
  live row owns but whose attachment id differs; they are never deleted.
- `--apply` **deletes permanently** (no trash). It refuses, deleting nothing, when the reference
  check fails, when there are candidates but no listed file matches any attachment row (wrong or
  empty database; the dry run prints a note), when the audit row cannot be written, or when there
  are more candidates than `--max-deletes` (default 100). It writes two audit rows
  (`attachment_sweep.started` and `.finished`, counts only).
- **After a database restore**, run `--apply` only with `--grace-hours` at or above the hours
  since the dump plus 24: files uploaded after the dump look like orphans and would be deleted
  for good.
- Never put production `GOOGLE_DRIVE_*` values into a non-production or restore-drill
  environment.
- Run a dry run first and compare the count with what you expect, then `--apply`.
- Run it before `bug-reports-purge` (see its section), so purged files are not left as orphans.

| Exit | Meaning |
|---|---|
| 0 | done (also a dry run) |
| 1 | not configured, refused, Drive or settings error; one fixed line. Files already deleted stay deleted; running again is safe |
| 64 | usage error |

Run it where both Google and Postgres are reachable: the running API container
(`docker exec org-admin-api /app/.venv/bin/python -m app.cli attachments-sweep`). The `migrate`
service may have no route to Google (it is only on the internal `db` network); confirm the
network layout in the deployment repo before the first production run.
