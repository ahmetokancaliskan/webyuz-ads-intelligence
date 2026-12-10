"""OS-backed secret storage.

Secrets (OAuth refresh tokens, the Google Ads developer token, AI provider
keys) are stored only in the operating system's credential vault:

* Windows  -> Windows Credential Manager (keyring's WinVaultKeyring)
* macOS    -> Keychain
* Linux    -> Secret Service (GNOME Keyring / KWallet)

The database stores only a *reference* (service + username), never the value.
If no secure backend is available the store fails closed: there is no
plaintext fallback.
"""

from __future__ import annotations

import threading
from typing import Protocol

import keyring
import keyring.errors
from keyring.backend import KeyringBackend

# Windows Credential Manager limits a generic credential blob to 2560 bytes.
MAX_SECRET_BYTES = 2048

_INSECURE_BACKENDS = (
    "keyring.backends.fail",
    "keyring.backends.null",
    "keyrings.alt",  # plaintext / weakly-encrypted file backends
)


class SecretStoreError(RuntimeError):
    pass


class SecretStoreUnavailableError(SecretStoreError):
    pass


class SecretStore(Protocol):
    @property
    def backend_name(self) -> str: ...

    def set(self, service: str, username: str, value: str) -> None: ...

    def get(self, service: str, username: str) -> str | None: ...

    def delete(self, service: str, username: str) -> None: ...


def _validate(value: str) -> None:
    if not value or not value.strip():
        raise SecretStoreError("empty secret")
    if len(value.encode("utf-8")) > MAX_SECRET_BYTES:
        raise SecretStoreError("secret exceeds maximum size")


class KeyringSecretStore:
    """Production store backed by the OS keyring."""

    def __init__(self, backend: KeyringBackend | None = None) -> None:
        self._backend = backend or keyring.get_keyring()
        module = type(self._backend).__module__
        if any(module.startswith(prefix) for prefix in _INSECURE_BACKENDS):
            raise SecretStoreUnavailableError(
                f"no secure OS credential store available (backend: {module})"
            )

    @property
    def backend_name(self) -> str:
        b = type(self._backend)
        return f"{b.__module__}.{b.__name__}"

    def set(self, service: str, username: str, value: str) -> None:
        _validate(value)
        try:
            self._backend.set_password(service, username, value)
        except keyring.errors.KeyringError as exc:
            raise SecretStoreError("could not write secret") from exc

    def get(self, service: str, username: str) -> str | None:
        try:
            value: str | None = self._backend.get_password(service, username)
            return value
        except keyring.errors.KeyringError as exc:
            raise SecretStoreError("could not read secret") from exc

    def delete(self, service: str, username: str) -> None:
        try:
            self._backend.delete_password(service, username)
        except keyring.errors.PasswordDeleteError:
            return  # already absent
        except keyring.errors.KeyringError as exc:
            raise SecretStoreError("could not delete secret") from exc


class InMemorySecretStore:
    """Test-only store. Never used in production builds (see app factory)."""

    def __init__(self) -> None:
        self._data: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()

    @property
    def backend_name(self) -> str:
        return "memory (test only)"

    def set(self, service: str, username: str, value: str) -> None:
        _validate(value)
        with self._lock:
            self._data[(service, username)] = value

    def get(self, service: str, username: str) -> str | None:
        with self._lock:
            return self._data.get((service, username))

    def delete(self, service: str, username: str) -> None:
        with self._lock:
            self._data.pop((service, username), None)
