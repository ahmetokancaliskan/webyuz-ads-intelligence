from __future__ import annotations

from webyuz_backend.security.redaction import REDACTED, redact, redact_text


def test_redacts_google_tokens() -> None:
    text = "token ya29.a0AfB_byC-xyz and refresh 1//0gABCDEFGHIJKLMNOPQRSTUVWXYZ"
    out = redact_text(text)
    assert "ya29." not in out
    assert "1//0g" not in out


def test_redacts_client_secret_and_keys() -> None:
    out = redact_text("GOCSPX-abcdefgh12345 sk-ant-api03-abcdefghijkl AIza" + "A" * 35)
    assert out.count(REDACTED) == 3


def test_redacts_bearer_header() -> None:
    assert "abc" not in redact_text("Authorization: Bearer abcdefghijklmnop")


def test_redacts_sensitive_keys_recursively() -> None:
    data = {"user": "okan", "nested": {"refresh_token": "x", "items": [{"api_key": "y"}]}}
    out = redact(data)
    assert out["user"] == "okan"
    assert out["nested"]["refresh_token"] == REDACTED
    assert out["nested"]["items"][0]["api_key"] == REDACTED
