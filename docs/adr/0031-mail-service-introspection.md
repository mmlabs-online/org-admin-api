# ADR-0031: mail:send app credentials and introspection for mail-service

Status: Accepted (plan gate, USR-45, owner, 2026-12-07)
Date: 2026-12-07

Amends ADR-0016 §1 (class-4 routes carry `{key}`), ADR-0021 §1/§11 and ADR-0022 §1 (the `admin` app may hold
`releases` only).

## Context
mail-service (spec M5, R3, §6.3) is a public service: callers authenticate with an org-admin-api app credential
with scope `mail:send`. Keys are stored only as hashes (ADR-0016), so mail-service cannot verify an `mmak_` key
alone and must ask this service. The spec had no section for serving another service's credentials; a dated
bullet in spec §5.8 records the owner's approval.

## Decision

1. **Scopes.** Two runtime scopes (ADR-0022 §3: no app lock, throttled `last_used_at`), one scope per key,
   at most 2 active per (app, scope) as before.
   - `mail:send`: accepted on no org-admin-api route; it is only ever introspected. Issuable for any enabled
     app and for `admin` (amends ADR-0021 §11 / ADR-0022 §1: the `admin` app may hold `releases` and
     `mail:send`).
   - `credentials:introspect`: issuable only for the app with key `mail-service` (409
     `scope_not_allowed_for_app` for any other app; `admin` keeps 409 `admin_app`).
2. **Route.** `POST /api/v1/app-credentials/introspect`, R3 class 4 (a) with the app fixed by the server
   (`RequireServiceCredential`, app `mail-service`): the first class-4 route without `{key}`. Caller checks
   as in ADR-0016 §4: 401s, disabled app, other app (403 `app_credential_mismatch`), wrong scope (403
   `app_credential_scope`). No CORS. R9 exception: a verb route answering 200, not 201.
3. **Semantics.** Body `{"token": "<string>"}`, at most 1 KiB, `extra="forbid"`. Answer `200 {"active": true,
   "app_key", "scope": "mail:send"}` when the token parses as `mmak_<key_id>_<secret>`, the row exists, the
   SHA-256 compares equal in constant time, it is not revoked, its app is active and its scope is `mail:send`.
   Anything else is the single body `{"active": false}`, never a reason. JSON, RFC 7662-shaped but not RFC 7662.
   ADR-0005 ("no introspection") is about access tokens and is unchanged. Always `Cache-Control: no-store`.
4. **Limits.** Per IP before auth 600 per 60 s, per caller key after auth 600 per 60 s, failed caller auth per
   IP 20 per 60 s (own bucket); an `active: false` answer never counts as a failed authentication. In-process
   buckets (ADR-0002), multiplied if workers are added. All in config.
5. **Audit and logging.** No row on success (a read; precedent ADR-0022 §9). Denied caller calls write
   `app_credential.introspected` rows in the same transaction. One log line with the public key ids only; the
   token is never logged, audited or echoed (R11).
6. **`last_used_at`.** A throttled touch (60 s) of the target key on `active: true` only.
7. **Accepted risks.** An oracle limited to `mail:send` keys for one revocable caller; revocation lag of at most
   60 s (mail-service cache) plus one request; coupling of this service's availability with the public
   mail-service (mitigated by the consumer contract in `docs/consumers.md`); the app key `mail-service` is
   hard-coded (app keys are immutable; register it before any other use of the name); the downgrade of the
   migration deletes every `mail:send` and `credentials:introspect` key.
8. **Ops (owner).** Register the `mail-service` app (`join_policy=closed`, no origins, no roles); issue keys
   with `admin:*`; runtime keys live only in runtime deploy environments (ADR-0022 §2), the `mail:send` key
   of org-admin-api included.

## Rejected
- Reusing `authenticate` for the subject token (it audits and throws; a shared `_lookup` is used instead).
- A `?key=` query parameter for the app match (a query-controlled app check).
- Token exchange or a JWT for mail-service (mail-service §6.3 fixes introspection).
- A network allowlist for the route (breaks if mail-service moves; key and limits suffice for v1).
- Restricting the `mail-service` app to `credentials:introspect` only (it also needs a `releases` key).
