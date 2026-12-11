"""Secret redaction for logs and error payloads.

Defense in depth: code must never log secrets in the first place, but if a
value slips through (an exception message containing a token, for example)
these filters replace it before it reaches disk.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"

_SENSITIVE_KEY = re.compile(
    r"(token|secret|password|passwd|authorization|api[_-]?key|refresh|credential|cookie|"
    r"developer[_-]?token|client[_-]?secret|code_verifier|session)",
    re.IGNORECASE,
)

_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Google OAuth access tokens and refresh tokens
    re.compile(r"ya29\.[0-9A-Za-z\-_]+"),
    re.compile(r"1//[0-9A-Za-z\-_]{20,}"),
    # Google OAuth client secrets
    re.compile(r"GOCSPX-[0-9A-Za-z\-_]+"),
    # Google API keys
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    # Anthropic / OpenAI style keys
    re.compile(r"sk-ant-[0-9A-Za-z\-_]{10,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{20,}"),
    # Meta (Graph API) access tokens and token query parameters
    re.compile(r"EAA[0-9A-Za-z]{20,}"),
    re.compile(r"(?i)access_token=[^&\s\"']+"),
    # Bearer headers
    re.compile(r"(?i)bearer\s+[0-9A-Za-z\-_.=~+/]{8,}"),
    # JWTs
    re.compile(r"eyJ[0-9A-Za-z\-_]+\.[0-9A-Za-z\-_]+\.[0-9A-Za-z\-_]+"),
)


def redact_text(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def is_sensitive_key(key: str) -> bool:
    return bool(_SENSITIVE_KEY.search(key))


def redact(value: Any, _depth: int = 0) -> Any:
    """Recursively redact a structure. Keys that look sensitive are masked entirely."""
    if _depth > 8:
        return REDACTED
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {
            k: (REDACTED if isinstance(k, str) and is_sensitive_key(k) else redact(v, _depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(redact(v, _depth + 1) for v in value)
    return value
