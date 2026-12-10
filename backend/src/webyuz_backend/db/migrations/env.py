from __future__ import annotations

from alembic import context
from sqlalchemy import Connection

from webyuz_backend.db import models  # noqa: F401  (register tables)
from webyuz_backend.db.base import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    connection: Connection | None = context.config.attributes.get("connection")
    if connection is None:
        raise RuntimeError("migrations must be run through webyuz_backend.db.migrate")
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite needs batch mode for ALTER TABLE
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
