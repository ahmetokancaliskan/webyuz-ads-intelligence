from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from webyuz_backend.app import bootstrap_database
from webyuz_backend.config import Settings
from webyuz_backend.db import migrate


def test_sqlite_pragmas(settings: Settings) -> None:
    engine = bootstrap_database(settings)
    with engine.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert c.execute(text("PRAGMA busy_timeout")).scalar() == 5000
    engine.dispose()


def test_migrations_round_trip(settings: Settings) -> None:
    engine = bootstrap_database(settings)
    assert migrate.current_revision(engine) == migrate.head_revision(engine)
    migrate.downgrade(engine, "base")
    assert migrate.current_revision(engine) is None
    with engine.connect() as c:
        tables = c.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).scalars()
        assert set(tables) <= {"alembic_version"}
    migrate.upgrade(engine)
    assert migrate.current_revision(engine) == migrate.head_revision(engine)
    engine.dispose()


def test_sectors_seeded(settings: Settings) -> None:
    engine = bootstrap_database(settings)
    with engine.connect() as c:
        n = c.execute(text("SELECT count(*) FROM sector_profiles")).scalar()
        taxi = c.execute(text("SELECT name_tr FROM sector_profiles WHERE code='taxi'")).scalar()
    assert n == 19
    assert taxi == "Taksi"
    engine.dispose()


def test_bootstrap_is_idempotent(settings: Settings) -> None:
    bootstrap_database(settings).dispose()
    engine = bootstrap_database(settings)
    assert migrate.current_revision(engine) == migrate.head_revision(engine)
    engine.dispose()


def test_customer_id_constraint(settings: Settings) -> None:
    import pytest
    from sqlalchemy.exc import IntegrityError

    engine = bootstrap_database(settings)
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO google_ads_accounts (id, customer_id, resource_name, is_manager,"
                " is_test_account, created_at, updated_at) VALUES"
                " ('a', '123', 'customers/123', 0, 0, '2026-01-01', '2026-01-01')"
            )
        )
    engine.dispose()


def test_migrations_with_percent_in_path(tmp_path: Path) -> None:
    """Windows paths are URL-encoded (C: -> C%3A); configparser must not choke on '%'."""
    from webyuz_backend.db.engine import create_db_engine, sqlite_url

    db = tmp_path / "C:drive" / "webyuz.db"  # rendered as C%3Adrive in the URL
    db.parent.mkdir()
    engine = create_db_engine(sqlite_url(db))
    migrate.upgrade(engine)
    assert migrate.current_revision(engine) == migrate.head_revision(engine)
    engine.dispose()
