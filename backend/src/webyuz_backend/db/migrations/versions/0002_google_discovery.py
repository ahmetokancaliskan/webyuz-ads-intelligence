"""google discovery fields

Revision ID: 0002_google_discovery
Revises: 0001_initial
Create Date: 2026-12-10
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_google_discovery"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("google_connections") as batch:
        batch.add_column(sa.Column("last_discovered_at", sa.DateTime(timezone=True)))
    with op.batch_alter_table("account_access") as batch:
        batch.add_column(sa.Column("hidden", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("account_access") as batch:
        batch.drop_column("hidden")
    with op.batch_alter_table("google_connections") as batch:
        batch.drop_column("last_discovered_at")
