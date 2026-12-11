"""Encrypted export and import of backups (ADR-026).

Export: an existing backup (already integrity-checked) is encrypted with a
passphrase into ``exports/`` and streamed to the user; the temporary file is
removed after the response. Import: the uploaded file is decrypted into a
temporary file, checked (integrity, a schema revision this app knows) and
stored as ``webyuz-<time>-imported.db`` next to the other backups. It is not
applied: the user restores it with the normal staged restore.
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from webyuz_backend.db import maintenance, migrate
from webyuz_backend.security.backup_crypto import BackupCryptoError, decrypt_file, encrypt_file
from webyuz_backend.services.errors import NotFoundError, ServiceError

EXPORT_SUFFIX = ".wyzbak"
MAX_IMPORT_BYTES = 2 * 1024**3


def export_dir(data_dir: Path) -> Path:
    d = data_dir / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_backup(backup_dir: Path, data_dir: Path, name: str, passphrase: str) -> Path:
    try:
        source = maintenance.resolve_backup(backup_dir, name)
    except maintenance.BackupError as exc:
        raise NotFoundError("Yedek bulunamadı.", code="backup_invalid") from exc
    target = export_dir(data_dir) / f"{uuid.uuid4().hex}{EXPORT_SUFFIX}"
    try:
        encrypt_file(source, target, passphrase)
    except BackupCryptoError as exc:
        target.unlink(missing_ok=True)
        raise ServiceError("Parola en az 12 karakter olmalı.", code=exc.code) from exc
    return target


def import_backup(upload: Path, backup_dir: Path, passphrase: str) -> maintenance.BackupInfo:
    plain = upload.with_suffix(".db.tmp")
    try:
        try:
            decrypt_file(upload, plain, passphrase)
        except BackupCryptoError as exc:
            raise ServiceError(
                "Dosya açılamadı: parola yanlış veya dosya bozuk.", code=exc.code
            ) from exc
        try:
            ok = maintenance.check_integrity(plain).ok
            revision = maintenance.stored_revision(plain)
        except sqlite3.DatabaseError:
            ok, revision = False, None
        if not ok:
            raise ServiceError("Dosyadaki veritabanı bozuk.", code="backup_damaged")
        if revision not in migrate.known_revisions():
            raise ServiceError(
                "Yedek bu uygulamanın tanımadığı bir sürümden.", code="backup_unknown_version"
            )
        target = backup_dir / maintenance.backup_name("imported")
        plain.replace(target)
        return maintenance.resolve_backup_info(target)
    finally:
        for p in (plain, Path(f"{plain}-wal"), Path(f"{plain}-shm"), upload):
            p.unlink(missing_ok=True)
