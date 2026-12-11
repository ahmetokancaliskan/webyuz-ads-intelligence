"""Outbound HTTP for the web site audit, hardened against SSRF (SECURITY T-17, ADR-023).

The audit fetches pages the user points at (a client's web site and the final
URLs of its ads). Those URLs, and every redirect, are untrusted:

* only ``http``/``https`` on ports 80/443, no credentials in the URL;
* host names that only make sense inside a network (``localhost``, ``*.local``,
  single-label names) are refused before any lookup;
* the connection itself goes through :class:`GuardedBackend`, which resolves the
  host once, refuses the connection if **any** address is not globally routable
  (private, loopback, link-local, CGNAT, multicast, reserved, IPv4-mapped forms)
  and then connects to that exact address. TLS still verifies the original host
  name. A DNS answer that changes between the check and the connect (rebinding)
  cannot reach an internal address;
* redirects are followed by hand (at most 5), each one re-checked;
* GET only, no cookies kept, no proxy from the environment, size and time limits.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

USER_AGENT = "Mozilla/5.0 (compatible; WebYuzSiteCheck/1.0; +https://webyuz.com)"
ALLOWED_PORTS = frozenset({80, 443})
MAX_REDIRECTS = 5
MAX_BYTES = 2 * 1024 * 1024
MAX_URL = 2048
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet")
_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class BlockedURLError(Exception):
    """The URL (or an address it resolves to) is not allowed. ``code`` is safe to show."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped or ip.sixtofour
        if mapped is not None:
            return _ip_allowed(mapped)
        if ip.teredo is not None:
            return False
    return ip.is_global and not ip.is_multicast


def check_url(url: str) -> str:
    """Return the URL unchanged if it may be fetched, else raise BlockedURLError."""
    if len(url) > MAX_URL:
        raise BlockedURLError("url_too_long")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise BlockedURLError("invalid_url") from None
    if parts.scheme not in ("http", "https"):
        raise BlockedURLError("scheme_not_allowed")
    if parts.username or parts.password:
        raise BlockedURLError("credentials_in_url")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise BlockedURLError("invalid_url")
    port = port or (443 if parts.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise BlockedURLError("port_not_allowed")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        if "." not in host or host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
            raise BlockedURLError("host_not_allowed") from None
    else:
        if not _ip_allowed(ip):
            raise BlockedURLError("address_not_allowed")
    return url


Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


class GuardedBackend(httpcore.SyncBackend):
    """Resolve once, check every address, connect to the checked address."""

    def __init__(self, resolver: Resolver = system_resolver) -> None:
        self._resolve = resolver

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        if port not in ALLOWED_PORTS:
            raise httpcore.ConnectError("blocked:port_not_allowed")
        try:
            addresses = self._resolve(host, port)
        except OSError:
            raise httpcore.ConnectError("dns_failed") from None
        if not addresses:
            raise httpcore.ConnectError("dns_failed")
        for a in addresses:
            if not _ip_allowed(ipaddress.ip_address(a.split("%", 1)[0])):
                raise httpcore.ConnectError("blocked:address_not_allowed")
        return super().connect_tcp(
            addresses[0], port, timeout, local_address, list(socket_options or [])
        )


def make_client(resolver: Resolver = system_resolver) -> httpx.Client:
    """An httpx client whose every TCP connection goes through GuardedBackend."""
    transport = httpx.HTTPTransport(retries=0)
    transport._pool = httpcore.ConnectionPool(
        ssl_context=ssl.create_default_context(),
        max_connections=4,
        network_backend=GuardedBackend(resolver),
    )
    return httpx.Client(
        transport=transport,
        follow_redirects=False,
        trust_env=False,
        timeout=_TIMEOUT,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5"},
        cookies=None,
    )


@dataclass(slots=True)
class FetchResult:
    url: str
    final_url: str
    status_code: int | None = None
    error_code: str | None = None
    redirects: list[str] = field(default_factory=list)
    elapsed_ms: int = 0
    content_type: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""
    bytes: int = 0
    truncated: bool = False


def _classify(exc: Exception) -> str:
    text = str(exc)
    if text.startswith("blocked:"):
        return text
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.ConnectError):
        if "CERTIFICATE" in text.upper() or "SSL" in text.upper():
            return "tls_error"
        return "dns_failed" if "dns_failed" in text else "connect_failed"
    return f"http_error:{type(exc).__name__}"


_KEPT_HEADERS = ("content-type", "x-robots-tag", "strict-transport-security", "location")


def fetch(
    client: httpx.Client, url: str, *, clock: Callable[[], float] = time.monotonic
) -> FetchResult:
    """GET a page, following up to 5 checked redirects. Never raises for network errors."""
    result = FetchResult(url=url, final_url=url)
    started = clock()
    current = url
    try:
        for hop in range(MAX_REDIRECTS + 1):
            check_url(current)
            with client.stream("GET", current) as resp:
                result.status_code = resp.status_code
                result.final_url = current
                if resp.is_redirect and "location" in resp.headers:
                    if hop == MAX_REDIRECTS:
                        result.error_code = "too_many_redirects"
                        break
                    nxt = urljoin(current, resp.headers["location"])
                    result.redirects.append(nxt)
                    current = nxt
                    continue
                result.headers = {
                    k: resp.headers[k][:500] for k in _KEPT_HEADERS if k in resp.headers
                }
                result.content_type = resp.headers.get("content-type")
                chunks: list[bytes] = []
                size = 0
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        result.truncated = True
                        break
                    chunks.append(chunk)
                raw = b"".join(chunks)
                result.bytes = size if not result.truncated else MAX_BYTES
                ctype = (result.content_type or "").lower()
                if "html" in ctype or ctype.startswith("text/"):
                    result.body = raw.decode(resp.encoding or "utf-8", errors="replace")
                break
    except BlockedURLError as exc:
        result.error_code = f"blocked:{exc.code}"
    except httpx.HTTPError as exc:
        result.error_code = _classify(exc)
    result.elapsed_ms = int((clock() - started) * 1000)
    return result
