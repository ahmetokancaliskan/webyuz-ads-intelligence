"""Change requests and their event history (Phase 5, ADR-022).

Revision ID: 0011_change_requests
Revises: 0010_ai_chat_usage
Create Date: 2026-12-11 07:28:01.197719
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_change_requests"
down_revision: str | None = "0010_ai_chat_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("ads_account_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("target", sa.JSON(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(length=600), nullable=False),
        sa.Column("risk", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("finding_fingerprint", sa.String(length=600), nullable=True),
        sa.Column("revert_of_id", sa.String(length=36), nullable=True),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("resource_name", sa.String(length=255), nullable=True),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reverted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "action IN ('pause_keyword','enable_keyword','add_campaign_negative',"
            "'remove_campaign_negative')",
            name=op.f("ck_change_requests_change_action_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('draft','validated','applying','applied','failed','rejected',"
            "'reverted','interrupted')",
            name=op.f("ck_change_requests_change_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["ads_account_id"],
            ["google_ads_accounts.id"],
            name=op.f("fk_change_requests_ads_account_id_google_ads_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["revert_of_id"],
            ["change_requests.id"],
            name=op.f("fk_change_requests_revert_of_id_change_requests"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_requests")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_change_requests_idempotency_key")),
    )
    with op.batch_alter_table("change_requests", schema=None) as batch_op:
        batch_op.create_index(
            "ix_change_requests_account_created", ["ads_account_id", "created_at"], unique=False
        )

    op.create_table(
        "change_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("change_id", sa.String(length=36), nullable=False),
        sa.Column("event", sa.String(length=24), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operations", sa.Integer(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["change_id"],
            ["change_requests.id"],
            name=op.f("fk_change_events_change_id_change_requests"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_events")),
    )
    with op.batch_alter_table("change_events", schema=None) as batch_op:
        batch_op.create_index("ix_change_events_change", ["change_id"], unique=False)
        batch_op.create_index("ix_change_events_occurred", ["occurred_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("change_events", schema=None) as batch_op:
        batch_op.drop_index("ix_change_events_occurred")
        batch_op.drop_index("ix_change_events_change")

    op.drop_table("change_events")
    with op.batch_alter_table("change_requests", schema=None) as batch_op:
        batch_op.drop_index("ix_change_requests_account_created")

    op.drop_table("change_requests")
