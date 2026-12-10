"""Runs only on Windows: verifies the real Windows Credential Manager backend."""

from __future__ import annotations

import secrets
import sys

import pytest

from webyuz_backend.vault.store import KeyringSecretStore

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager only")


def test_default_backend_is_credential_manager() -> None:
    """What production gets: keyring's default, resolved to a concrete backend."""
    assert KeyringSecretStore().backend_name == "keyring.backends.Windows.WinVaultKeyring"


def test_credential_manager_round_trip() -> None:
    from keyring.backends.Windows import WinVaultKeyring

    store = KeyringSecretStore(WinVaultKeyring())
    service = "WebYuzAdsIntelligence-test"
    user = f"pytest:{secrets.token_hex(4)}"
    value = "1//0g" + secrets.token_urlsafe(80)  # refresh-token sized value
    try:
        store.set(service, user, value)
        assert store.get(service, user) == value
    finally:
        store.delete(service, user)
    assert store.get(service, user) is None
