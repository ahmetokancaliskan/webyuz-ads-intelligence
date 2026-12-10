"""Turkish-aware text helpers.

Python's str.lower() maps 'I' -> 'i' and 'İ' -> 'i̇' (i + combining dot), which
is wrong for Turkish. These helpers implement the Turkish casing rules and an
accent-folded search key so that "cicekci", "ÇİÇEKÇİ" and "Çiçekçi" match.
"""

from __future__ import annotations

import unicodedata

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_TR_UPPER = str.maketrans({"i": "İ", "ı": "I"})
_FOLD = str.maketrans(
    {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"}
)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def tr_lower(text: str) -> str:
    return nfc(text).translate(_TR_LOWER).lower()


def tr_upper(text: str) -> str:
    return nfc(text).translate(_TR_UPPER).upper()


def search_key(text: str) -> str:
    """Lower-cased, accent-folded, whitespace-collapsed key for matching."""
    folded = tr_lower(text).translate(_FOLD)
    # strip any remaining combining marks
    decomposed = unicodedata.normalize("NFKD", folded)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.split())


def clean_text(text: str) -> str:
    """NFC-normalise, trim and collapse internal whitespace; strip control chars."""
    t = nfc(text)
    t = "".join(c for c in t if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return " ".join(t.split())
