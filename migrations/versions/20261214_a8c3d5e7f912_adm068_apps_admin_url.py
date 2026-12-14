"""adm068 apps admin_url

Revision ID: a8c3d5e7f912
Revises: f3a91c5d8e27
Create Date: 2026-12-14 10:00:00.000000

ADM-068 (spec §5.18): `apps.admin_url`, the link to an app's own admin UI. Nullable, no default,
no index; the rules (https, origin in `origins`, environment) live in the service. No data step:
every row stays NULL.

Lossy downgrade: stored admin URLs are dropped.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a8c3d5e7f912"
down_revision: str | Sequence[str] | None = "f3a91c5d8e27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("apps", sa.Column("admin_url", sa.String(length=2048), nullable=True))


def downgrade() -> None:
    """Downgrade schema (lossy: stored admin URLs are dropped)."""
    op.drop_column("apps", "admin_url")
