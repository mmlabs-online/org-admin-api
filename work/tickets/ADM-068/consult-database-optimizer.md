**Consult (database-optimizer): `apps.admin_url` column, ADM-068.** Read-only. I read the ticket, `app/modules/rbac/models.py`, `app/modules/audit/diff.py`, `schemas.py` (grep only), the USR-38 migration and spec §5.18.

## Findings
- **Where the column goes.** The `App` model is in `/home/user/org-admin-api/app/modules/rbac/models.py:59-139`. Its last column is `super_admin_role_id` at line 139. Every constraint is a named `CheckConstraint` in `__table_args__` (lines 63-109), and the naming convention yields `ck_apps_<name>`.
- **Alembic head.** The head is `f3a91c5d8e27` (`migrations/versions/20261207_f3a91c5d8e27_usr45_mail_credential_scopes.py:20-21`, which revises `e7b2c4f9a316`). The chain I checked is linear: `d4a8e2c6f175` → `e7b2c4f9a316` → `f3a91c5d8e27`. I only grepped revisions dated 20261125 and later, so confirm with `alembic heads` before writing the migration.
- **Migration precedent.** `migrations/versions/20261126_e7b2c4f9a316_usr38_apps_super_admin_role.py:29-64` is a good template:
  - It uses `op.add_column` with a nullable column.
  - It creates checks as `op.create_check_constraint(op.f("ck_apps_<name>"), "apps", "<sql>")`.
  - The downgrade drops the checks in reverse order, then the column.
- **Audit.** `APP` in `/home/user/org-admin-api/app/modules/audit/diff.py:13-23` is the allowlist. `snapshot()` and `diff()` (lines 48-66) store only changed fields as `{"from","to"}`. A `None` to string change is recorded naturally, and a no-op PATCH produces an empty diff. Nothing else is needed in the audit module.
- **Schemas.** `AppCreate`, `AppUpdate` and `AppRead` carry `origins` at `schemas.py:60`, `:77` and `:114`. `AppUpdate` runs a `field_validator` that calls `normalize_origins`.
- **Write-path caveat.** The `schemas.py` lines at `:154`, `:172` and `:177` are other models that also normalize `origins`, probably the CLI or manifest. I did not read them. Check whether any of them write to `apps.origins`.

## Recommendations
1. **Column.** Add `admin_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)`, with no default and no `server_default`.
   - `String(2048)` matches the spec's "at most 2048" limit. Postgres `varchar(n)` and `text` perform the same, so the length mainly serves as a backstop and documentation.
   - Use plain `String(2048)`, not `Text`, so the model matches the migration exactly and `alembic check` shows no drift.
   - Do not add a `server_default`. Existing rows stay NULL, and the add is metadata-only, so it takes only a brief ACCESS EXCLUSIVE lock.
2. **CHECK constraints.** Add at most one cheap, stable guard and leave everything else in the application. The DB cannot know the app's resulting origins, the environment, or the normalization rules.
   - Optional: `ck_apps_admin_url_length`, `admin_url IS NULL OR char_length(admin_url) <= 2048`. It is redundant with `varchar(2048)`, so I recommend skipping it.
   - Optional: `ck_apps_admin_url_https`, `admin_url IS NULL OR admin_url LIKE 'https://%'`. Loopback `http` is allowed outside staging and production per Q17, so do not add this check unless Ming decides on https-only (OQ98 and OQ100). If he does, it must follow that decision.
   - Recommended: add no CHECK. This matches the spec's "one nullable column, no index" (§5.18 line 462). Environment-dependent rules belong in the service, since a DB CHECK would break dev and CI data.
3. **Migration.**
   - Add one new file with `down_revision = "f3a91c5d8e27"`, named like `20261214_<rev>_adm068_apps_admin_url.py`.
   - Upgrade is `op.add_column("apps", sa.Column("admin_url", sa.String(length=2048), nullable=True))`.
   - Downgrade is `op.drop_column("apps", "admin_url")`. It is lossy, and the docstring should say so, as USR-38 does. No preflight is needed.
   - There is no data backfill, no index (nothing filters or sorts on it) and no `CONCURRENTLY` concern.
4. **`alembic check`.** The only drift risk is a type or length mismatch between the model and the migration. Use `String(2048)` in both. Do not add a CHECK to one side only.
5. **Audit.**
   - Append `"admin_url"` to the `APP` tuple, after `"origins"`.
   - Take the snapshot before `setattr` in the update service, as the existing code does.
   - Create the audit entry with `admin_url` in the after-snapshot, so the create diff records `from: None`, `to: url`.
   - The URL is not a secret, but it is user-supplied. Keep it only in `changes`, never in logs or error `details`; echo only the field name and the reason (R5).
6. **Origins guard (OQ97).** Do the "origins change leaves `admin_url` orphaned" check in the service, using the effective post-change values. Be careful with the CLI `register` path, which replaces the origin set. Do not rely on the DB for this.
7. **Tests.** Add a migration round-trip test if the repo has a pattern for one, such as upgrade, downgrade and upgrade again. Otherwise CI's `alembic check` plus the model test is enough.

## Risks
- **Model and migration length mismatch.** Making them disagree (for example `Text` in one and `String(2048)` in the other) fails `alembic check` and CI.
- **Drift from adding a CHECK later.** A CHECK that encodes environment or origin rules would make existing rows invalid when settings change.
- **Lossy downgrade.** Rolling back drops all stored URLs. This is acceptable for an optional link, but the migration docstring must say so.
- **Parser confusion** is the real security risk, not the column. It is covered in the ticket notes (reject `@`, `\`, `%`, whitespace and control characters). Store the normalized form, not the raw input.
- **Audit allowlist.** If `admin_url` is forgotten in `APP`, the field would not be audited and R4 would be silently violated. Add an audit test that asserts the before/after values.

## Open questions
- **Stored form.** Store the URL exactly as submitted, or the normalized form (OQ98 and OQ99)? I recommend normalized: lowercase host, no default port, and path and query kept as given, subject to Ming's OQ99 decision on URL shape. This decides whether `GET` returns what the caller sent.
- **Loopback and https.** Do not add a DB-level https CHECK until OQ100 (loopback and staging) is settled.
- **Origins write paths.** Is `schemas.py:154-177` the CLI or the manifest? I did not verify which paths write `apps.origins`.
- **OQ101.** The ticket consult recommends forbidding `admin_url` on the `admin` app, and spec §5.18 proposes allowing it. This has no impact on the column. It does affect whether a `key <> 'admin'` CHECK would ever be wanted, and I advise against one.
