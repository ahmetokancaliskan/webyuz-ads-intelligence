"""Turkish intent lexicons for search-term rules. Matched on ``search_key`` (folded) tokens.

Sector profiles may extend or override these (``definition.lexicon``) later;
the defaults are deliberately conservative to avoid negating useful traffic.
"""

from __future__ import annotations

from webyuz_backend.text import search_key

JOB = (
    "is ilani",
    "is ilanlari",
    "eleman",
    "eleman ariyor",
    "eleman araniyor",
    "kariyer",
    "maas",
    "maaslari",
    "is basvurusu",
    "staj",
    "stajyer",
    "cv",
    "ozgecmis",
    "personel alimi",
    "kadro",
    "job",
    "jobs",
    "career",
    "salary",
    "hiring",
)
FREE = ("bedava", "ucretsiz", "free", "parasiz", "bedavaya")
INFO = (
    "nedir",
    "nasil yapilir",
    "nasil",
    "ne demek",
    "ne ise yarar",
    "ne kadar surer",
    "wiki",
    "vikipedi",
    "ders",
    "pdf",
    "odev",
    "tarihi",
    "tanimi",
)
CTA = (
    "hemen",
    "simdi",
    "arayin",
    "ara",
    "randevu",
    "teklif al",
    "teklif",
    "basvur",
    "siparis",
    "satin al",
    "iletisim",
    "rezervasyon",
    "kesfet",
    "incele",
    "indir",
    "kayit ol",
    "call",
    "book",
    "order",
    "get",
)


def _norm(phrases: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(search_key(p).split()) for p in phrases)


_LEX = {"job": _norm(JOB), "free": _norm(FREE), "info": _norm(INFO), "cta": _norm(CTA)}


def match(kind: str, text: str) -> str | None:
    """The first lexicon phrase found as whole words in ``text``, or None."""
    words = search_key(text).split()
    for phrase in _LEX[kind]:
        n = len(phrase)
        for i in range(len(words) - n + 1):
            if tuple(words[i : i + n]) == phrase:
                return " ".join(phrase)
    return None
