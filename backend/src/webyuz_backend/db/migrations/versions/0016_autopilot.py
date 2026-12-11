"""Change request origin for the autopilot (Phase 8, ADR-029).

Revision ID: 0016_autopilot
Revises: 0015_invalid_clicks
Create Date: 2026-12-11 20:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_autopilot"
down_revision: str | None = "0015_invalid_clicks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("change_requests", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("origin", sa.String(length=10), server_default="user", nullable=False)
        )
        batch_op.create_check_constraint(
            op.f("ck_change_requests_change_origin_valid"), "origin IN ('user','autopilot')"
        )


def downgrade() -> None:
    with op.batch_alter_table("change_requests", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_change_requests_change_origin_valid"), type_="check")
        batch_op.drop_column("origin")
