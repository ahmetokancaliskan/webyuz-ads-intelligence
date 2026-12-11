"""Passphrase-encrypted backup files (ADR-026).

Format ``WYZBAK1``::

    magic(8) | salt(16) | log2_n(1) | r(1) | p(1) | nonce_prefix(7) | chunk_size(4, BE)
    then chunks: ciphertext_i (= plaintext_i + 16-byte GCM tag)

* Key: scrypt(passphrase, salt, N=2**17, r=8, p=1) → 32 bytes (AES-256).
* Each chunk is AES-256-GCM with nonce ``prefix(7) | counter(4, BE) | last(1)``
  and the whole header as associated data (STREAM construction), so chunks
  cannot be reordered, dropped or truncated without the tag check failing.
* The passphrase is never stored or logged; a wrong passphrase and a tampered
  file give the same error.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"WYZBAK1\n"
CHUNK = 1024 * 1024
TAG = 16
MIN_PASSPHRASE = 12
LOG2_N, R, P = 17, 8, 1
_HEADER = struct.Struct(">8s16sBBB7sI")


class BackupCryptoError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _key(passphrase: str, salt: bytes, log2_n: int, r: int, p: int) -> bytes:
    if not 14 <= log2_n <= 20 or not 1 <= r <= 16 or not 1 <= p <= 4:
        raise BackupCryptoError("bad_format")
    return Scrypt(salt=salt, length=32, n=2**log2_n, r=r, p=p).derive(passphrase.encode("utf-8"))


def _nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    return prefix + struct.pack(">IB", counter, 1 if last else 0)


def encrypt_file(src: Path, dst: Path, passphrase: str) -> None:
    if len(passphrase) < MIN_PASSPHRASE:
        raise BackupCryptoError("weak_passphrase")
    salt, prefix = os.urandom(16), os.urandom(7)
    header = _HEADER.pack(MAGIC, salt, LOG2_N, R, P, prefix, CHUNK)
    aead = AESGCM(_key(passphrase, salt, LOG2_N, R, P))
    size = src.stat().st_size
    with src.open("rb") as fin, dst.open("wb") as fout:
        fout.write(header)
        counter, done = 0, 0
        while True:
            block = fin.read(CHUNK)
            done += len(block)
            last = done >= size or len(block) < CHUNK
            fout.write(aead.encrypt(_nonce(prefix, counter, last), block, header))
            counter += 1
            if last:
                break
            if counter >= 2**32 - 1:
                raise BackupCryptoError("too_large")


def decrypt_file(src: Path, dst: Path, passphrase: str) -> None:
    """Decrypts into ``dst``; on any failure ``dst`` is removed."""
    try:
        with src.open("rb") as fin:
            header = fin.read(_HEADER.size)
            if len(header) != _HEADER.size:
                raise BackupCryptoError("bad_format")
            magic, salt, log2_n, r, p, prefix, chunk = _HEADER.unpack(header)
            if magic != MAGIC or not 4096 <= chunk <= 16 * CHUNK:
                raise BackupCryptoError("bad_format")
            aead = AESGCM(_key(passphrase, salt, log2_n, r, p))
            with dst.open("wb") as fout:
                counter = 0
                block = fin.read(chunk + TAG)
                while True:
                    nxt = fin.read(chunk + TAG)
                    last = not nxt
                    try:
                        fout.write(aead.decrypt(_nonce(prefix, counter, last), block, header))
                    except InvalidTag as exc:
                        raise BackupCryptoError("bad_passphrase_or_damaged") from exc
                    if last:
                        break
                    block, counter = nxt, counter + 1
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
