"""audit data streams

Revision ID: 0008_audit_data_streams
Revises: 0007_audit_engine
Create Date: 2026-12-10 20:14:33.370771
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_audit_data_streams"
down_revision: str | None = "0007_audit_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "location_daily_metrics",
        sa.Column("ads_account_id", sa.String(length=36), nullable=False),
        sa.Column("view", sa.String(length=16), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("country_criterion_id", sa.String(length=20), nullable=False),
        sa.Column("dimension", sa.String(length=32), nullable=False),
        sa.Column("impressions", sa.BigInteger(), nullable=False),
        sa.Column("clicks", sa.BigInteger(), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), nullable=False),
        sa.Column("conversions", sa.Float(), nullable=False),
        sa.Column("conversions_value_micros", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ads_account_id"],
            ["google_ads_accounts.id"],
            name=op.f("fk_location_daily_metrics_ads_account_id_google_ads_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "ads_account_id",
            "view",
            "date",
            "country_criterion_id",
            "dimension",
            name=op.f("pk_location_daily_metrics"),
        ),
    )
    op.create_table(
        "segment_daily_metrics",
        sa.Column("ads_account_id", sa.String(length=36), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("hour", sa.Integer(), nullable=False),
        sa.Column("device", sa.String(length=16), nullable=False),
        sa.Column("impressions", sa.BigInteger(), nullable=False),
        sa.Column("clicks", sa.BigInteger(), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), nullable=False),
        sa.Column("conversions", sa.Float(), nullable=False),
        sa.Column("conversions_value_micros", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["ads_account_id"],
            ["google_ads_accounts.id"],
            name=op.f("fk_segment_daily_metrics_ads_account_id_google_ads_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "ads_account_id", "date", "hour", "device", name=op.f("pk_segment_daily_metrics")
        ),
    )
    with op.batch_alter_table("campaign_daily_metrics", schema=None) as batch_op:
        batch_op.add_column(sa.Column("search_impression_share", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("search_budget_lost_is", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("search_rank_lost_is", sa.Float(), nullable=True))

    with op.batch_alter_table("campaigns", schema=None) as batch_op:
        batch_op.add_column(sa.Column("target_google_search", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("target_search_network", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("target_content_network", sa.Boolean(), nullable=True))
        batch_op.add_column(
            sa.Column("positive_geo_target_type", sa.String(length=32), nullable=True)
        )

    with op.batch_alter_table("google_ads_accounts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("auto_tagging_enabled", sa.Boolean(), nullable=True))

    with op.batch_alter_table("sync_jobs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("data_version", sa.Integer(), server_default="1", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("sync_jobs", schema=None) as batch_op:
        batch_op.drop_column("data_version")

    with op.batch_alter_table("google_ads_accounts", schema=None) as batch_op:
        batch_op.drop_column("auto_tagging_enabled")

    with op.batch_alter_table("campaigns", schema=None) as batch_op:
        batch_op.drop_column("positive_geo_target_type")
        batch_op.drop_column("target_content_network")
        batch_op.drop_column("target_search_network")
        batch_op.drop_column("target_google_search")

    with op.batch_alter_table("campaign_daily_metrics", schema=None) as batch_op:
        batch_op.drop_column("search_rank_lost_is")
        batch_op.drop_column("search_budget_lost_is")
        batch_op.drop_column("search_impression_share")

    op.drop_table("segment_daily_metrics")
    op.drop_table("location_daily_metrics")
