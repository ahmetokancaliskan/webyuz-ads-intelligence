"""Allow 'diagnostic' sync jobs so live checks count toward the API budget (ADR-032).

Revision ID: 0018_diagnostic_jobs
Revises: 0017_meta_ads
Create Date: 2026-12-11 21:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0018_diagnostic_jobs"
down_revision: str | None = "0017_meta_ads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("sync_jobs", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_sync_jobs_kind_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_sync_jobs_kind_valid"), "kind IN ('account_sync','discovery','diagnostic')"
        )


def downgrade() -> None:
    op.execute("DELETE FROM sync_jobs WHERE kind = 'diagnostic'")
    with op.batch_alter_table("sync_jobs", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_sync_jobs_kind_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_sync_jobs_kind_valid"), "kind IN ('account_sync','discovery')"
        )
