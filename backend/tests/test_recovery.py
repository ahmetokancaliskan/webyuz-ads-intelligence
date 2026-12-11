"""Startup recovery: damaged database, failed migration, restore over a damaged file."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from webyuz_backend.app import MigrationFailedError, bootstrap_database
from webyuz_backend.config import Settings
from webyuz_backend.db import maintenance, migrate, recovery
from webyuz_backend.db.engine import make_session_factory
from webyuz_backend.db.models import AuditLogEntry, Client
from webyuz_backend.services.notifications import list_notifications
from webyuz_backend.text import search_key


def _seed(settings: Settings, name: str) -> None:
    engine = bootstrap_database(settings)
    with make_session_factory(engine)() as s:
        s.add(Client(name=name, search_key=search_key(name)))
        s.commit()
    engine.dispose()


def _damage(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[0:100] = b"\x00" * 100  # wipe the SQLite header
    path.write_bytes(bytes(data))


def _clients(engine: object) -> list[str]:
    with make_session_factory(engine)() as s:  # type: ignore[arg-type]
        return [c.name for c in s.scalars(select(Client))]


def test_healthy_database_is_left_alone(settings: Settings) -> None:
    _seed(settings, "Bir")
    engine = bootstrap_database(settings)
    assert _clients(engine) == ["Bir"]
    assert not (settings.data_dir / "recovery").exists()
    engine.dispose()


def test_damaged_database_is_quarantined_and_restored_from_newest_valid_backup(
    settings: Settings,
) -> None:
    _seed(settings, "Yedekteki")
    good = maintenance.create_backup(settings.db_path, settings.backup_dir, label="manual")
    # A newer but broken backup must be skipped.
    broken = settings.backup_dir / "webyuz-29991231T000000Z-manual.db"
    broken.write_bytes(b"not a database")
    _seed(settings, "Sonradan")
    _damage(settings.db_path)
    assert not recovery.is_healthy(settings.db_path)

    engine = bootstrap_database(settings)
    assert _clients(engine) == ["Yedekteki"]
    quarantined = list((settings.data_dir / "recovery").glob("webyuz-corrupt-*.db"))
    assert len(quarantined) == 1  # kept, never deleted
    with make_session_factory(engine)() as s:
        entry = s.scalars(select(AuditLogEntry).where(AuditLogEntry.action == "db.recovered")).one()
        assert entry.details["kind"] == "corrupt_restored"
        assert entry.details["restored_from"] == good.name
        notes = [n for n in list_notifications(s) if n.kind.startswith("db_")]
    assert [(n.kind, n.severity) for n in notes] == [("db_corrupt_restored", "warning")]
    assert notes[0].params["file"] == quarantined[0].name
    # The event is recorded once, not on every start.
    engine.dispose()
    engine = bootstrap_database(settings)
    with make_session_factory(engine)() as s:
        assert (
            len(
                s.scalars(select(AuditLogEntry).where(AuditLogEntry.action == "db.recovered")).all()
            )
            == 1
        )
    engine.dispose()


def test_damaged_database_without_backup_starts_empty(settings: Settings) -> None:
    _seed(settings, "Kayıp")
    _damage(settings.db_path)
    engine = bootstrap_database(settings)
    assert _clients(engine) == []
    with make_session_factory(engine)() as s:
        kinds = [n.kind for n in list_notifications(s)]
    assert "db_corrupt_reset" in kinds
    assert list((settings.data_dir / "recovery").glob("webyuz-corrupt-*.db"))
    engine.dispose()


def test_failed_migration_puts_the_pre_migration_backup_back(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(settings, "Korunan")
    engine = bootstrap_database(settings)
    migrate.downgrade(engine, "0013_site_audit_measurement")
    engine.dispose()
    real_upgrade = migrate.upgrade

    def half_then_fail(engine: object, revision: str = "head") -> None:
        real_upgrade(engine, revision)  # type: ignore[arg-type]
        raise RuntimeError("boom")

    monkeypatch.setattr(migrate, "upgrade", half_then_fail)
    with pytest.raises(MigrationFailedError):
        bootstrap_database(settings)
    monkeypatch.setattr(migrate, "upgrade", real_upgrade)

    from webyuz_backend.db.engine import create_db_engine, sqlite_url

    check = create_db_engine(sqlite_url(settings.db_path))
    assert migrate.current_revision(check) == "0013_site_audit_measurement"
    assert _clients(check) == ["Korunan"]
    check.dispose()
    # Next start (fixed version) migrates and reports the rollback once.
    engine = bootstrap_database(settings)
    with make_session_factory(engine)() as s:
        kinds = [n.kind for n in list_notifications(s)]
    assert "db_migration_rolled_back" in kinds
    engine.dispose()


def test_staged_restore_over_a_damaged_file(settings: Settings) -> None:
    _seed(settings, "Geri")
    info = maintenance.create_backup(settings.db_path, settings.backup_dir, label="manual")
    maintenance.stage_restore(settings.db_path, settings.backup_dir, info.name)
    _damage(settings.db_path)
    engine = bootstrap_database(settings)
    assert _clients(engine) == ["Geri"]
    assert list((settings.data_dir / "recovery").glob("webyuz-corrupt-*.db"))
    engine.dispose()


def test_unreadable_pending_event_is_dropped(settings: Settings) -> None:
    d = settings.data_dir / "recovery"
    d.mkdir(parents=True)
    (d / recovery.PENDING_EVENT).write_text("{broken", encoding="utf-8")
    assert recovery.take_pending_event(settings.data_dir) is None
    assert not (d / recovery.PENDING_EVENT).exists()
