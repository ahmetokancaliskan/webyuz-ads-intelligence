"""GA4 and Tag Manager summary on site audits (Phase 6, ADR-024).

Revision ID: 0013_site_audit_measurement
Revises: 0012_site_audits
Create Date: 2026-12-11 10:20:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_site_audit_measurement"
down_revision: str | None = "0012_site_audits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("site_audits") as batch:
        batch.add_column(
            sa.Column("with_measurement", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("measurement", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("site_audits") as batch:
        batch.drop_column("measurement")
        batch.drop_column("with_measurement")
