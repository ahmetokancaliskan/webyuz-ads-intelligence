from __future__ import annotations

import pytest
from keyring.backend import KeyringBackend
from keyring.backends.fail import Keyring as FailKeyring

from webyuz_backend.vault.store import (
    MAX_SECRET_BYTES,
    KeyringSecretStore,
    SecretStoreError,
    SecretStoreUnavailableError,
)


class DictKeyring(KeyringBackend):
    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.data: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, username: str, password: str) -> None:
        self.data[(service, username)] = password

    def get_password(self, service: str, username: str) -> str | None:
        return self.data.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        import keyring.errors

        if (service, username) not in self.data:
            raise keyring.errors.PasswordDeleteError("missing")
        del self.data[(service, username)]


def test_fail_backend_refused() -> None:
    with pytest.raises(SecretStoreUnavailableError):
        KeyringSecretStore(FailKeyring())


def test_round_trip() -> None:
    store = KeyringSecretStore(DictKeyring())
    store.set("svc", "user", "value-1")
    assert store.get("svc", "user") == "value-1"
    store.delete("svc", "user")
    assert store.get("svc", "user") is None
    store.delete("svc", "user")  # idempotent


def test_rejects_empty_and_oversized() -> None:
    store = KeyringSecretStore(DictKeyring())
    with pytest.raises(SecretStoreError):
        store.set("svc", "user", "   ")
    with pytest.raises(SecretStoreError):
        store.set("svc", "user", "x" * (MAX_SECRET_BYTES + 1))
