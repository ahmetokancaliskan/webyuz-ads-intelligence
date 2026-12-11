"""Backup, restore and integrity checks for the SQLite store.

Backups use SQLite's online backup API, which produces a consistent snapshot
even while the WAL is active. Restores are *staged*: the chosen backup is
validated, copied next to the live database and swapped in at the next
startup, before any connection is opened.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BACKUP_NAME_RE = re.compile(r"^webyuz-\d{8}T\d{6}Z(-[a-z0-9_]{1,32})?\.db$")
PENDING_RESTORE_NAME = "restore-pending.db"


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BackupInfo:
    name: str
    size_bytes: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    ok: bool
    integrity: list[str]
    foreign_key_violations: int


def check_integrity(db_path: Path) -> IntegrityReport:
    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as conn:
        rows = [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    return IntegrityReport(
        ok=rows == ["ok"] and not fk, integrity=rows, foreign_key_violations=len(fk)
    )


def stored_revision(db_path: Path) -> str | None:
    """Alembic revision recorded in a database file (None if absent)."""
    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as conn:
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
    return str(row[0]) if row else None


def backup_name(label: str | None = None) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = f"webyuz-{stamp}-{label}.db" if label else f"webyuz-{stamp}.db"
    if not BACKUP_NAME_RE.match(name):
        raise BackupError("invalid backup label")
    return name


def create_backup(db_path: Path, backup_dir: Path, *, label: str | None = None) -> BackupInfo:
    if not db_path.exists():
        raise BackupError("database does not exist")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    suffix = f"-{label}" if label else ""
    name = f"webyuz-{stamp}{suffix}.db"
    if not BACKUP_NAME_RE.match(name):
        raise BackupError("invalid backup label")
    target = backup_dir / name
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    report = check_integrity(target)
    if not report.ok:
        target.unlink(missing_ok=True)
        raise BackupError("backup failed integrity check")
    return _info(target)


def list_backups(backup_dir: Path) -> list[BackupInfo]:
    if not backup_dir.exists():
        return []
    items = [_info(p) for p in backup_dir.iterdir() if BACKUP_NAME_RE.match(p.name)]
    return sorted(items, key=lambda b: b.name, reverse=True)


def resolve_backup(backup_dir: Path, name: str) -> Path:
    """Map a user-supplied name to a file inside backup_dir (no path traversal)."""
    if not BACKUP_NAME_RE.match(name):
        raise BackupError("invalid backup name")
    path = (backup_dir / name).resolve()
    if path.parent != backup_dir.resolve() or not path.is_file():
        raise BackupError("backup not found")
    return path


def stage_restore(db_path: Path, backup_dir: Path, name: str) -> None:
    source = resolve_backup(backup_dir, name)
    report = check_integrity(source)
    if not report.ok:
        raise BackupError("backup failed integrity check")
    shutil.copy2(source, db_path.parent / PENDING_RESTORE_NAME)


def apply_pending_restore(db_path: Path, backup_dir: Path) -> bool:
    """Called at startup before the engine is created. Returns True if a restore happened."""
    pending = db_path.parent / PENDING_RESTORE_NAME
    if not pending.exists():
        return False
    if db_path.exists():
        try:
            create_backup(db_path, backup_dir, label="pre_restore")
        except (BackupError, sqlite3.DatabaseError):
            # The live file is damaged: keep it aside instead of failing the restore.
            from webyuz_backend.db.recovery import quarantine

            quarantine(db_path, db_path.parent)
    for suffix in ("-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
    pending.replace(db_path)
    return True


def resolve_backup_info(path: Path) -> BackupInfo:
    return _info(path)


def _info(path: Path) -> BackupInfo:
    st = path.stat()
    return BackupInfo(
        name=path.name,
        size_bytes=st.st_size,
        created_at=datetime.fromtimestamp(st.st_mtime, UTC),
    )
