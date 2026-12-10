"""One-shot loopback receiver for the OAuth redirect.

* Binds 127.0.0.1 on a random port, serves exactly one path.
* Never logs the request line (it carries the authorization code).
* The response page is static: nothing from the request is reflected into it.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

CALLBACK_PATH = "/oauth2/callback"

_PAGE = """<!doctype html><html lang="tr"><head><meta charset="utf-8">
<title>WebYüz Ads Intelligence</title>
<style>body{{font-family:system-ui,sans-serif;background:#111;color:#eee;display:grid;
place-items:center;height:100vh;margin:0}}main{{text-align:center;max-width:28rem}}</style>
</head><body><main><h1>{title}</h1><p>{body}</p></main></body></html>"""

_OK = _PAGE.format(
    title="Bağlantı alındı",
    body="Bu sekmeyi kapatıp WebYüz Ads Intelligence uygulamasına dönebilirsiniz.",
).encode("utf-8")
_FAIL = _PAGE.format(
    title="Bağlantı tamamlanmadı",
    body="Uygulamaya dönüp ayrıntıları görebilir ve yeniden deneyebilirsiniz.",
).encode("utf-8")


@dataclass(frozen=True, slots=True)
class CallbackResult:
    code: str | None
    state: str | None
    error: str | None


class _Server(HTTPServer):
    result: CallbackResult | None
    done: threading.Event


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = "WebYuz"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        return  # the query string holds the authorization code

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        if parts.path != CALLBACK_PATH or self.server.done.is_set():
            self._send(404, b"")
            return
        params = parse_qs(parts.query, max_num_fields=20)

        def one(name: str) -> str | None:
            values = params.get(name)
            return values[0][:4096] if values else None

        state = one("state")
        if state is None:  # not an OAuth redirect (prefetch, stray request)
            self._send(400, _FAIL)
            return
        result = CallbackResult(code=one("code"), state=state, error=one("error"))
        self.server.result = result
        self._send(200, _OK if result.code and not result.error else _FAIL)
        self.server.done.set()


class LoopbackReceiver:
    def __init__(self, host: str = "127.0.0.1") -> None:
        self._server = _Server((host, 0), _Handler)
        self._server.result = None
        self._server.done = threading.Event()
        self._server.timeout = 0.5
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True
        )
        self._thread.start()

    @property
    def redirect_uri(self) -> str:
        port = self._server.server_address[1]
        return f"http://127.0.0.1:{port}{CALLBACK_PATH}"

    def wait(self, timeout: float) -> CallbackResult | None:
        """Block until a callback arrives, the receiver is closed, or timeout."""
        self._server.done.wait(timeout)
        return self._server.result

    def close(self) -> None:
        self._server.done.set()
        self._server.shutdown()
        self._server.server_close()
