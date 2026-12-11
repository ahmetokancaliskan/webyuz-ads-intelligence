"""Facts read from a page's static HTML (no JavaScript is run).

Tags added at runtime by JavaScript (e.g. by a tag manager) are invisible here,
so tag findings are worded "not seen in the page source", never "missing".
"""

from __future__ import annotations

import contextlib
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

GTM_RE = re.compile(r"\bGTM-[A-Z0-9]{4,10}\b")
GTAG_SRC_RE = re.compile(
    r"googletagmanager\.com/gtag/js\?id=((?:G|AW|GT|DC)-[A-Z0-9-]{4,20})", re.I
)
GTAG_CONFIG_RE = re.compile(r"gtag\(\s*['\"]config['\"]\s*,\s*['\"]((?:G|AW)-[A-Z0-9-]{4,20})['\"]")
AW_RE = re.compile(r"\bAW-\d{6,12}\b")
CONVERSION_EVENT_RE = re.compile(r"gtag\(\s*['\"]event['\"]\s*,\s*['\"]conversion['\"]")
WHATSAPP_HOSTS = ("wa.me", "api.whatsapp.com", "web.whatsapp.com")
MAX_LINKS = 400


def normalize(url: str) -> str:
    """Drop the fragment; keep the query (it can select a different page)."""
    p = urlsplit(url)
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", p.query, ""))


@dataclass
class PageFacts:
    title: str | None = None
    meta_description: str | None = None
    viewport: str | None = None
    robots: str | None = None
    canonical: str | None = None
    lang: str | None = None
    h1_count: int = 0
    forms: int = 0
    tel_links: list[str] = field(default_factory=list)
    mailto_links: int = 0
    whatsapp_links: int = 0
    phone_inputs: int = 0
    internal_links: list[str] = field(default_factory=list)
    images: int = 0
    images_without_alt: int = 0
    insecure_resources: int = 0
    gtm_ids: list[str] = field(default_factory=list)
    ga4_ids: list[str] = field(default_factory=list)
    ads_ids: list[str] = field(default_factory=list)
    conversion_event: bool = False

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["internal_links"] = d["internal_links"][:50]
        d["tel_links"] = d["tel_links"][:10]
        return d


class _Parser(HTMLParser):
    def __init__(self, base: str, host: str, https: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.base, self.host, self.https = base, host, https
        self.f = PageFacts()
        self._in_title = False
        self._title: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        f = self.f
        if tag == "html" and a.get("lang"):
            f.lang = a["lang"][:20]
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "description":
                f.meta_description = a.get("content", "")[:500]
            elif name == "viewport":
                f.viewport = a.get("content", "")[:200]
            elif name in ("robots", "googlebot") and f.robots is None:
                f.robots = a.get("content", "")[:200].lower()
        elif tag == "link" and "canonical" in a.get("rel", "").lower():
            f.canonical = urljoin(self.base, a.get("href", ""))[:2048]
        elif tag == "h1":
            f.h1_count += 1
        elif tag == "form":
            f.forms += 1
        elif tag == "input" and a.get("type", "").lower() == "tel":
            f.phone_inputs += 1
        elif tag == "img":
            f.images += 1
            if not a.get("alt", "").strip():
                f.images_without_alt += 1
        elif tag == "a":
            self._link(a.get("href", "").strip())
        if self.https and tag in ("script", "img", "iframe", "link", "source", "video", "audio"):
            src = a.get("src") or (a.get("href") if tag == "link" else "")
            if src and src.lower().startswith("http://"):
                f.insecure_resources += 1

    def _link(self, href: str) -> None:
        f, low = self.f, href.lower()
        if low.startswith("tel:"):
            f.tel_links.append(href[4:].strip()[:40])
        elif low.startswith("mailto:"):
            f.mailto_links += 1
        elif low.startswith(("http://", "https://", "/")) or (low and ":" not in low.split("/")[0]):
            full = urljoin(self.base, href)
            host = (urlsplit(full).hostname or "").lower()
            if host in WHATSAPP_HOSTS:
                f.whatsapp_links += 1
            elif _same_site(host, self.host) and len(f.internal_links) < MAX_LINKS:
                f.internal_links.append(normalize(full))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and len(self._title) < 50:
            self._title.append(data)

    def close(self) -> None:
        super().close()
        title = " ".join("".join(self._title).split())
        self.f.title = title[:300] or None


def _bare(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def _same_site(a: str, b: str) -> bool:
    return bool(a) and _bare(a) == _bare(b)


def extract(html: str, url: str) -> PageFacts:
    parts = urlsplit(url)
    p = _Parser(url, (parts.hostname or "").lower(), parts.scheme == "https")
    with contextlib.suppress(Exception):  # malformed HTML: keep what was read
        p.feed(html)
        p.close()
    f = p.f
    gtag = set(GTAG_SRC_RE.findall(html)) | set(GTAG_CONFIG_RE.findall(html))
    f.gtm_ids = sorted(set(GTM_RE.findall(html)))[:10]
    f.ga4_ids = sorted(g for g in gtag if g.upper().startswith("G-"))[:10]
    f.ads_ids = sorted({g for g in gtag if g.upper().startswith("AW-")} | set(AW_RE.findall(html)))[
        :10
    ]
    f.conversion_event = bool(CONVERSION_EVENT_RE.search(html))
    f.internal_links = list(dict.fromkeys(f.internal_links))
    return f
