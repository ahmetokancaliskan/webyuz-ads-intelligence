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
    # keyring auto-registers every KeyringBackend subclass. A negative priority
    # keeps this test double out of keyring.get_keyring() and its chainer
    # (which is how it once ended up "selected" on Windows CI).
    priority = -1  # type: ignore[assignment]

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


def _chain(*members: KeyringBackend) -> KeyringBackend:
    from keyring.backends.chainer import ChainerBackend

    class FakeChain(ChainerBackend):
        backends = list(members)  # type: ignore[assignment]  # noqa: RUF012
        priority = -1  # type: ignore[assignment]  # never auto-selected (see DictKeyring)

    return FakeChain()


def test_chainer_resolves_to_first_secure_member() -> None:
    secure = DictKeyring()
    store = KeyringSecretStore(_chain(FailKeyring(), secure))
    assert store.backend_name.endswith("DictKeyring")
    store.set("svc", "u", "value-123")
    assert secure.data[("svc", "u")] == "value-123"


def test_chainer_with_only_insecure_members_fails_closed() -> None:
    with pytest.raises(SecretStoreUnavailableError):
        KeyringSecretStore(_chain(FailKeyring()))


def test_test_doubles_are_never_auto_selected() -> None:
    """keyring registers every subclass; ours must not win default detection."""
    from keyring import backend
    from keyring.core import _detect_backend

    _chain(FailKeyring(), DictKeyring())  # make sure the classes exist
    chosen = _detect_backend()
    assert not type(chosen).__module__.startswith("tests.")
    assert all(
        not type(b).__module__.startswith("tests.") or b.priority < 0
        for b in backend.get_all_keyring()
    )
