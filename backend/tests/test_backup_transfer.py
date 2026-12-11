"""Encrypted backup export/import (ADR-026)."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from webyuz_backend.config import Settings
from webyuz_backend.security.backup_crypto import (
    CHUNK,
    BackupCryptoError,
    decrypt_file,
    encrypt_file,
)

PASS = "çok-gizli-parola-ğüş"


def _hdr(p: str) -> dict[str, str]:
    return {"X-Backup-Passphrase": base64.urlsafe_b64encode(p.encode()).decode().rstrip("=")}


@pytest.mark.parametrize("size", [0, 10, CHUNK, CHUNK + 1, 3 * CHUNK])
def test_round_trip_at_chunk_boundaries(tmp_path: Path, size: int) -> None:
    src, enc, out = tmp_path / "a", tmp_path / "a.enc", tmp_path / "a.out"
    src.write_bytes(bytes(i % 251 for i in range(size)))
    encrypt_file(src, enc, PASS)
    assert enc.read_bytes()[:8] == b"WYZBAK1\n"
    decrypt_file(enc, out, PASS)
    assert out.read_bytes() == src.read_bytes()


def test_wrong_passphrase_tampering_and_truncation_fail(tmp_path: Path) -> None:
    src, enc, out = tmp_path / "a", tmp_path / "a.enc", tmp_path / "a.out"
    src.write_bytes(b"x" * (2 * CHUNK + 5))
    encrypt_file(src, enc, PASS)
    with pytest.raises(BackupCryptoError, match="bad_passphrase_or_damaged"):
        decrypt_file(enc, out, "yanlis-parola-12345")
    assert not out.exists()
    data = bytearray(enc.read_bytes())
    data[100] ^= 1
    (tmp_path / "t.enc").write_bytes(bytes(data))
    with pytest.raises(BackupCryptoError):
        decrypt_file(tmp_path / "t.enc", out, PASS)
    # Dropping the last chunk must not decrypt as a shorter valid file.
    whole = enc.read_bytes()
    (tmp_path / "cut.enc").write_bytes(whole[: len(whole) - (5 + 16)])
    with pytest.raises(BackupCryptoError):
        decrypt_file(tmp_path / "cut.enc", out, PASS)
    (tmp_path / "junk.enc").write_bytes(b"not a backup at all")
    with pytest.raises(BackupCryptoError, match="bad_format"):
        decrypt_file(tmp_path / "junk.enc", out, PASS)
    with pytest.raises(BackupCryptoError, match="weak_passphrase"):
        encrypt_file(src, enc, "kısa")


def test_export_then_import_through_the_api(client: TestClient, settings: Settings) -> None:
    client.post("/api/v1/clients", json={"name": "Şifreli Müşteri"})
    name = client.post("/api/v1/maintenance/backups").json()["name"]

    r = client.post(f"/api/v1/maintenance/backups/{name}/export", json={"passphrase": PASS})
    assert r.status_code == 200
    assert r.content[:8] == b"WYZBAK1\n"
    assert b"\xc5\x9eifreli" not in r.content  # client name not readable
    assert 'filename="' in r.headers["content-disposition"]
    assert not list((settings.data_dir / "exports").iterdir())  # temp file removed

    bad = client.post(
        "/api/v1/maintenance/backups/import", content=r.content, headers=_hdr("yanlis-parola-12345")
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "bad_passphrase_or_damaged"
    assert PASS not in bad.text

    ok = client.post("/api/v1/maintenance/backups/import", content=r.content, headers=_hdr(PASS))
    assert ok.status_code == 201
    imported = ok.json()["name"]
    assert imported.endswith("-imported.db")
    assert imported in [b["name"] for b in client.get("/api/v1/maintenance/backups").json()]
    assert client.post(f"/api/v1/maintenance/backups/{imported}/restore").status_code == 202
    assert not list((settings.data_dir / "exports").iterdir())
    actions = [e["action"] for e in client.get("/api/v1/maintenance/audit-log").json()]
    assert "backup.export" in actions
    assert "backup.import" in actions


def test_import_rejects_foreign_databases_and_short_passphrases(
    client: TestClient, tmp_path: Path
) -> None:
    import sqlite3

    foreign = tmp_path / "foreign.db"
    with sqlite3.connect(foreign) as c:
        c.execute("CREATE TABLE x (a)")
    enc = tmp_path / "foreign.enc"
    encrypt_file(foreign, enc, PASS)
    r = client.post(
        "/api/v1/maintenance/backups/import", content=enc.read_bytes(), headers=_hdr(PASS)
    )
    assert r.json()["error"]["code"] == "backup_unknown_version"
    r = client.post("/api/v1/maintenance/backups/import", content=b"x", headers=_hdr("kısa"))
    assert r.json()["error"]["code"] == "weak_passphrase"
    r = client.post("/api/v1/maintenance/backups/x.db/export", json={"passphrase": PASS})
    assert r.status_code == 404
    r = client.post("/api/v1/maintenance/backups/../../etc/export", json={"passphrase": PASS})
    assert r.status_code == 404
