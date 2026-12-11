"""Invalid click stream for the click-quality module (Phase 8, ADR-028).

Revision ID: 0015_invalid_clicks
Revises: 0014_reports
Create Date: 2026-12-11 19:40:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_invalid_clicks"
down_revision: str | None = "0014_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invalid_click_daily_metrics",
        sa.Column("ads_account_id", sa.String(length=36), nullable=False),
        sa.Column("campaign_id", sa.String(length=20), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("clicks", sa.BigInteger(), nullable=False),
        sa.Column("invalid_clicks", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ads_account_id"],
            ["google_ads_accounts.id"],
            name=op.f("fk_invalid_click_daily_metrics_ads_account_id_google_ads_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "ads_account_id", "campaign_id", "date", name=op.f("pk_invalid_click_daily_metrics")
        ),
    )
    with op.batch_alter_table("sync_jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("invalid_clicks_status", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("invalid_clicks_error", sa.String(length=120), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sync_jobs", schema=None) as batch_op:
        batch_op.drop_column("invalid_clicks_error")
        batch_op.drop_column("invalid_clicks_status")
    op.drop_table("invalid_click_daily_metrics")
