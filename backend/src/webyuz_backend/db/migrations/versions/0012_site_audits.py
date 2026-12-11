"""Web site audit runs and fetched pages (Phase 6, ADR-023).

Revision ID: 0012_site_audits
Revises: 0011_change_requests
Create Date: 2026-12-11 08:41:31.922410
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_site_audits"
down_revision: str | None = "0011_change_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "site_audits",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.String(length=36), nullable=False),
        sa.Column("ads_account_id", sa.String(length=36), nullable=True),
        sa.Column("start_url", sa.String(length=2048), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("findings", sa.JSON(), nullable=False),
        sa.Column("with_pagespeed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pagespeed", sa.JSON(), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed')",
            name=op.f("ck_site_audits_site_audit_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["ads_account_id"],
            ["google_ads_accounts.id"],
            name=op.f("fk_site_audits_ads_account_id_google_ads_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["clients.id"],
            name=op.f("fk_site_audits_client_id_clients"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_site_audits")),
    )
    with op.batch_alter_table("site_audits", schema=None) as batch_op:
        batch_op.create_index(
            "ix_site_audits_client_created", ["client_id", "created_at"], unique=False
        )

    op.create_table(
        "site_pages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("audit_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("final_url", sa.String(length=2048), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("redirects", sa.JSON(), nullable=False),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["audit_id"],
            ["site_audits.id"],
            name=op.f("fk_site_pages_audit_id_site_audits"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_site_pages")),
    )
    with op.batch_alter_table("site_pages", schema=None) as batch_op:
        batch_op.create_index("ix_site_pages_audit", ["audit_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("site_pages", schema=None) as batch_op:
        batch_op.drop_index("ix_site_pages_audit")

    op.drop_table("site_pages")
    with op.batch_alter_table("site_audits", schema=None) as batch_op:
        batch_op.drop_index("ix_site_audits_client_created")

    op.drop_table("site_audits")
