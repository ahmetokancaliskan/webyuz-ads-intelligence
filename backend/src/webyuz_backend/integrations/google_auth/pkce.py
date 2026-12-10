"""PKCE helpers (RFC 7636). The verifier never leaves this process."""

from __future__ import annotations

import base64
import hashlib
import secrets


def new_verifier() -> str:
    # 96 random bytes -> 128 URL-safe chars (the RFC maximum). Only unreserved chars.
    return secrets.token_urlsafe(96)[:128]


def challenge_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def new_state() -> str:
    return secrets.token_urlsafe(32)
