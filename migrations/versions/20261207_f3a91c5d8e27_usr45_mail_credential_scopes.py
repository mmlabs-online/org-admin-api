"""usr45 mail credential scopes

Revision ID: f3a91c5d8e27
Revises: e7b2c4f9a316
Create Date: 2026-12-07 09:00:00.000000

USR-45 (ADR-0031): widens `ck_app_credentials_scope_valid` with the runtime scopes `mail:send`
and `credentials:introspect`. No new column or index.

`downgrade()` deletes every `mail:send` and `credentials:introspect` key (revocation by removal;
the old CHECK would reject them), then restores the previous list. mail-service loses auth until
keys are re-issued after a re-upgrade.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3a91c5d8e27"
down_revision: str | Sequence[str] | None = "e7b2c4f9a316"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "ck_app_credentials_scope_valid"
_OLD = (
    "scope IN ('manifest', 'releases', 'org-members:read', 'usage:read', 'usage:write', "
    "'limits:write')"
)
_NEW = (
    "scope IN ('manifest', 'releases', 'org-members:read', 'usage:read', 'usage:write', "
    "'limits:write', 'mail:send', 'credentials:introspect')"
)


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f(_NAME), "app_credentials", type_="check")
    op.create_check_constraint(op.f(_NAME), "app_credentials", _NEW)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM app_credentials WHERE scope IN ('mail:send', 'credentials:introspect')")
    op.drop_constraint(op.f(_NAME), "app_credentials", type_="check")
    op.create_check_constraint(op.f(_NAME), "app_credentials", _OLD)
