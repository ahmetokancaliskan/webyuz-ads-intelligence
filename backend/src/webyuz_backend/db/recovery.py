"""Startup recovery for the SQLite store (Phase 7, ADR-026).

Two situations are handled before any engine is created:

* **Corrupt database.** ``PRAGMA quick_check`` fails, or the file is not a
  database. The damaged file (with its ``-wal``/``-shm``) is moved to
  ``recovery/`` (never deleted) and the newest backup that passes
  ``integrity_check`` is copied in. Without a valid backup the app starts
  with an empty database; the damaged file stays in ``recovery/``.
* **Failed migration.** If ``alembic upgrade`` raises after a
  ``pre_migration`` backup was taken, that backup is copied back so the data
  stays readable by the previous app version.

What happened is written to ``recovery/last-recovery.json`` and moved into the
audit log once the database is open, so the notification center can show it.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from webyuz_backend.db import maintenance

RECOVERY_DIR = "recovery"
PENDING_EVENT = "last-recovery.json"


@dataclass(frozen=True, slots=True)
class RecoveryEvent:
    kind: str  # "corrupt_restored" | "corrupt_reset" | "migration_rolled_back"
    occurred_at: str
    quarantined: str | None = None
    restored_from: str | None = None
    detail: str | None = None


def is_healthy(db_path: Path) -> bool:
    """Fast structural check; False for a damaged or non-database file."""
    try:
        with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as conn:
            rows = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
    except sqlite3.DatabaseError:
        return False
    return rows == ["ok"]


def _sidecars(db_path: Path) -> list[Path]:
    return [Path(f"{db_path}{s}") for s in ("-wal", "-shm")]


def quarantine(db_path: Path, data_dir: Path) -> Path:
    """Move the database (and WAL/SHM) aside; returns the new path."""
    target_dir = data_dir / RECOVERY_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = target_dir / f"webyuz-corrupt-{stamp}.db"
    n = 1
    while target.exists():
        target = target_dir / f"webyuz-corrupt-{stamp}-{n}.db"
        n += 1
    db_path.replace(target)
    for src in _sidecars(db_path):
        if src.exists():
            src.replace(Path(f"{target}{src.name.removeprefix(db_path.name)}"))
    return target


def newest_valid_backup(backup_dir: Path) -> Path | None:
    for info in maintenance.list_backups(backup_dir):
        path = backup_dir / info.name
        try:
            if maintenance.check_integrity(path).ok:
                return path
        except sqlite3.DatabaseError:
            continue
    return None


def _install(source: Path, db_path: Path) -> None:
    for s in _sidecars(db_path):
        s.unlink(missing_ok=True)
    tmp = db_path.with_name(db_path.name + ".restoring")
    shutil.copy2(source, tmp)
    tmp.replace(db_path)


def _save(data_dir: Path, event: RecoveryEvent) -> RecoveryEvent:
    d = data_dir / RECOVERY_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / PENDING_EVENT).write_text(json.dumps(asdict(event)), encoding="utf-8")
    return event


def _now() -> str:
    return datetime.now(UTC).isoformat()


def recover_if_corrupt(db_path: Path, backup_dir: Path, data_dir: Path) -> RecoveryEvent | None:
    if not db_path.exists() or is_healthy(db_path):
        return None
    moved = quarantine(db_path, data_dir)
    backup = newest_valid_backup(backup_dir)
    if backup is None:
        return _save(data_dir, RecoveryEvent("corrupt_reset", _now(), moved.name))
    _install(backup, db_path)
    return _save(data_dir, RecoveryEvent("corrupt_restored", _now(), moved.name, backup.name))


def roll_back_migration(
    db_path: Path, backup: Path, data_dir: Path, error: BaseException
) -> RecoveryEvent:
    _install(backup, db_path)
    return _save(
        data_dir,
        RecoveryEvent(
            "migration_rolled_back", _now(), restored_from=backup.name, detail=type(error).__name__
        ),
    )


def take_pending_event(data_dir: Path) -> RecoveryEvent | None:
    """Read and remove the stored event (called once the database is open)."""
    path = data_dir / RECOVERY_DIR / PENDING_EVENT
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        event = RecoveryEvent(**{k: raw.get(k) for k in RecoveryEvent.__dataclass_fields__})
    except (ValueError, TypeError):
        event = None
    path.unlink(missing_ok=True)
    return event
