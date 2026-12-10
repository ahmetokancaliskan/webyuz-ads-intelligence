from __future__ import annotations

import pytest

from webyuz_backend.text import clean_text, search_key, tr_lower, tr_upper


@pytest.mark.parametrize(
    ("src", "expected"),
    [("ISPARTA", "ısparta"), ("İSTANBUL", "istanbul"), ("Iğdır", "ığdır"), ("ÇİÇEKÇİ", "çiçekçi")],
)
def test_tr_lower(src: str, expected: str) -> None:
    assert tr_lower(src) == expected


def test_tr_upper() -> None:
    assert tr_upper("istanbul ılıca") == "İSTANBUL ILICA"


@pytest.mark.parametrize(
    "variant", ["Çiçekçi Şükrü", "ÇİÇEKÇİ ŞÜKRÜ", "cicekci sukru", "  çiçekçi   şükrü "]
)
def test_search_key_matches_variants(variant: str) -> None:
    assert search_key(variant) == "cicekci sukru"


def test_search_key_handles_decomposed_unicode() -> None:
    decomposed = "Çiçek"  # C + combining cedilla
    assert search_key(decomposed) == "cicek"


def test_clean_text_strips_control_chars() -> None:
    assert clean_text("Kombi​\u0000 Servisi‮") == "Kombi Servisi"
