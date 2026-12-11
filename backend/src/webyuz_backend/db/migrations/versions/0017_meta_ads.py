"""Meta Ads read-only data (Phase 8, ADR-030).

Revision ID: 0017_meta_ads
Revises: 0016_autopilot
Create Date: 2026-12-11 21:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_meta_ads"
down_revision: str | None = "0016_autopilot"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "meta_ad_accounts",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("account_id", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("currency_code", sa.String(length=3), nullable=True),
        sa.Column("time_zone", sa.String(length=64), nullable=True),
        sa.Column("account_status", sa.Integer(), nullable=True),
        sa.Column("disable_reason", sa.Integer(), nullable=True),
        sa.Column("business_name", sa.String(length=255), nullable=True),
        sa.Column("client_id", sa.String(length=36), nullable=True),
        sa.Column("visible", sa.Boolean(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.String(length=16), nullable=True),
        sa.Column("last_sync_error", sa.String(length=120), nullable=True),
        sa.Column("synced_from", sa.Date(), nullable=True),
        sa.Column("synced_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["clients.id"],
            name=op.f("fk_meta_ad_accounts_client_id_clients"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meta_ad_accounts")),
        sa.UniqueConstraint("account_id", name=op.f("uq_meta_ad_accounts_account_id")),
    )
    op.create_index("ix_meta_ad_accounts_client", "meta_ad_accounts", ["client_id"])
    op.create_table(
        "meta_campaigns",
        sa.Column("meta_account_id", sa.String(length=32), nullable=False),
        sa.Column("campaign_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=400), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=True),
        sa.Column("effective_status", sa.String(length=32), nullable=True),
        sa.Column("objective", sa.String(length=64), nullable=True),
        sa.Column("daily_budget_micros", sa.BigInteger(), nullable=True),
        sa.Column("lifetime_budget_micros", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["meta_account_id"],
            ["meta_ad_accounts.id"],
            name=op.f("fk_meta_campaigns_meta_account_id_meta_ad_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("meta_account_id", "campaign_id", name=op.f("pk_meta_campaigns")),
    )
    op.create_table(
        "meta_daily_metrics",
        sa.Column("meta_account_id", sa.String(length=32), nullable=False),
        sa.Column("campaign_id", sa.String(length=32), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("impressions", sa.BigInteger(), nullable=False),
        sa.Column("clicks", sa.BigInteger(), nullable=False),
        sa.Column("spend_micros", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["meta_account_id"],
            ["meta_ad_accounts.id"],
            name=op.f("fk_meta_daily_metrics_meta_account_id_meta_ad_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "meta_account_id", "campaign_id", "date", name=op.f("pk_meta_daily_metrics")
        ),
    )


def downgrade() -> None:
    op.drop_table("meta_daily_metrics")
    op.drop_table("meta_campaigns")
    op.drop_index("ix_meta_ad_accounts_client", table_name="meta_ad_accounts")
    op.drop_table("meta_ad_accounts")
