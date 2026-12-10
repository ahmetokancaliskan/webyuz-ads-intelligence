"""Starts the real backend process and exercises the sidecar protocol."""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.integration


def _start(tmp_path: Path, token: str) -> tuple[subprocess.Popen[str], int]:
    proc = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "webyuz_backend",
            "--data-dir",
            str(tmp_path),
            "--env",
            "production",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert proc.stdin is not None
    assert proc.stdout is not None
    proc.stdin.write(token + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    ready = json.loads(line)
    assert ready["event"] == "ready"
    return proc, int(ready["port"])


def test_sidecar_handshake_auth_and_parent_exit(tmp_path: Path) -> None:
    token = secrets.token_urlsafe(32)
    proc, port = _start(tmp_path, token)
    try:
        base = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{base}/api/v1/system/health").status_code == 401
        h = {"Authorization": f"Bearer {token}"}
        r = httpx.get(f"{base}/api/v1/system/info", headers=h)
        assert r.status_code == 200
        info = r.json()
        assert info["environment"] == "production"
        assert info["schema_revision"] == info["schema_head"]
        # production hides API docs
        assert httpx.get(f"{base}/openapi.json", headers=h).status_code == 404
        # logs must not contain the session token
        log = (tmp_path / "logs" / "backend.log").read_text(encoding="utf-8")
        assert token not in log

        # closing stdin == desktop shell exited -> backend must stop
        assert proc.stdin is not None
        proc.stdin.close()
        deadline = time.monotonic() + 15
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert proc.poll() is not None, "backend did not exit after stdin EOF"
    finally:
        if proc.poll() is None:
            proc.kill()


def test_refuses_short_token(tmp_path: Path) -> None:
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "webyuz_backend", "--data-dir", str(tmp_path)],
        input="short\n",
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode != 0
