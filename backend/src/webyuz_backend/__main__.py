"""Sidecar entry point.

Protocol with the desktop shell (see ARCHITECTURE.md §IPC):

1. Shell starts:  webyuz-backend --data-dir <dir> [--env production]
2. Shell writes the session token + "\\n" to stdin.
3. Backend binds 127.0.0.1 on an ephemeral port and prints one JSON line on
   stdout: {"event": "ready", "port": <int>, "version": "..."}
4. When stdin reaches EOF (shell exited or crashed) the backend shuts down.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn

from webyuz_backend import __version__
from webyuz_backend.config import Environment, Settings, default_data_dir
from webyuz_backend.logging_setup import configure_logging, get_logger
from webyuz_backend.security.auth import MIN_TOKEN_LENGTH


def _parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="webyuz-backend")
    p.add_argument("--data-dir", type=Path, default=None)
    p.add_argument("--env", choices=[e.value for e in Environment], default="production")
    p.add_argument("--port", type=int, default=0, help="0 = ephemeral (default)")
    p.add_argument(
        "--dev-token-env",
        action="store_true",
        help="development only: read token from WEBYUZ_DEV_TOKEN instead of stdin",
    )
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument(
        "--self-check",
        action="store_true",
        help="verify bundled dependencies (Google Ads client, AI SDK) load, then exit",
    )
    return p.parse_args(argv)


def _read_token(args: argparse.Namespace, env: Environment) -> str:
    if args.dev_token_env:
        if env is Environment.PRODUCTION:
            raise SystemExit("--dev-token-env is not allowed in production")
        token = os.environ.get("WEBYUZ_DEV_TOKEN", "")
    else:
        token = sys.stdin.readline().strip()
    if len(token) < MIN_TOKEN_LENGTH:
        raise SystemExit("missing or too short session token")
    return token


def _watch_parent(server: uvicorn.Server) -> None:
    """Exit when the shell closes our stdin (normal quit or crash)."""
    try:
        while sys.stdin.readline():
            pass
    except (OSError, ValueError):
        pass
    server.should_exit = True


def _self_check() -> None:
    """Offline packaging check: build the Ads client and load the services we use."""
    from webyuz_backend.integrations.google_ads.client import GoogleAdsGateway
    from webyuz_backend.integrations.google_ads.gateway import AdsCredentials

    gw = GoogleAdsGateway(AdsCredentials("x" * 22, "id", "secret", "refresh"))
    client = gw._client(None)
    for name in (
        "CustomerService",
        "GoogleAdsService",
        "AdGroupCriterionService",
        "CampaignCriterionService",
        "CampaignService",
    ):
        client.get_service(name)
    for type_name in ("MutateAdGroupCriteriaRequest", "MutateCampaignCriteriaRequest"):
        client.get_type(type_name)
    # The AI SDK must load too (no request is made; the key is a dummy).
    from webyuz_backend.ai.provider import AnthropicProvider

    AnthropicProvider("sk-ant-self-check")
    # Report renderers: bundled fonts, rule titles and the PDF/Excel libraries.
    from datetime import UTC, date, datetime

    from webyuz_backend.reports.builder import Column, ReportData, Table
    from webyuz_backend.reports.render import RENDERERS
    from webyuz_backend.reports.texts import rule_title

    day = date(2026, 1, 1)
    data = ReportData(
        language="tr",
        title="Öz denetim",
        client_name="Şirket",
        account_label="(000-000-0000)",
        currency="TRY",
        date_from=day,
        date_to=day,
        previous_from=day,
        previous_to=day,
        generated_at=datetime.now(UTC),
        synced_to=None,
        coverage_complete=True,
        meta=[],
        notes=[],
        tables=[
            Table(
                "İçerik", "Sheet", [Column("Ad"), Column("Tutar", "money")], [["ğüşiöç", 1_000_000]]
            )
        ],
    )
    for render in RENDERERS.values():
        if not render(data):
            raise RuntimeError("report_render_failed")
    rule_title("tr", "WEB-001")
    # Encrypted backups: the native cryptography backend must load in the bundle.
    import tempfile

    from webyuz_backend.security.backup_crypto import decrypt_file, encrypt_file

    with tempfile.TemporaryDirectory() as tmp:
        src, enc, out = Path(tmp, "a"), Path(tmp, "b"), Path(tmp, "c")
        src.write_bytes(b"self-check")
        encrypt_file(src, enc, "self-check-passphrase")
        decrypt_file(enc, out, "self-check-passphrase")
        if out.read_bytes() != b"self-check":
            raise RuntimeError("backup_crypto_failed")
    print(json.dumps({"self_check": "ok", "ads_api": client.version}), flush=True)


def main(argv: list[str] | None = None) -> None:
    args = _parse(argv)
    if args.self_check:
        _self_check()
        return
    env = Environment(args.env)
    settings = Settings(data_dir=(args.data_dir or default_data_dir()).resolve(), environment=env)
    settings.ensure_dirs()
    configure_logging(settings.log_dir)
    logging.getLogger("alembic").setLevel(logging.WARNING)
    log = get_logger("webyuz.main")

    token = _read_token(args, env)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # Prevent another process from binding the same port (port hijack).
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
    else:
        # POSIX: allow rebinding over TIME_WAIT after a restart (not sharing a live port).
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))
    # Listen before announcing "ready": early requests wait in the backlog until
    # uvicorn starts accepting, instead of being refused (startup race).
    sock.listen(128)
    port = sock.getsockname()[1]

    from webyuz_backend.app import MigrationFailedError, create_app

    try:
        app = create_app(settings, token=token, port=port, start_scheduler=True)
    except MigrationFailedError:
        # The shell shows this code instead of retrying (the data was restored).
        log.exception("backend.migration_failed")
        print(json.dumps({"event": "fatal", "code": "migration_failed"}), flush=True)
        sys.exit(3)
    config = uvicorn.Config(
        app,
        log_config=None,
        access_log=False,
        server_header=False,
        date_header=False,
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)

    if not args.dev_token_env:
        threading.Thread(target=_watch_parent, args=(server,), daemon=True).start()

    print(json.dumps({"event": "ready", "port": port, "version": __version__}), flush=True)
    log.info("backend.started", port=port, env=env.value, version=__version__)
    server.run(sockets=[sock])
    app.state.webyuz.scheduler.stop()
    app.state.webyuz.sync.shutdown()
    app.state.webyuz.site_audit.shutdown()
    log.info("backend.stopped")
    # A sync request in flight must not keep the process alive after the shell
    # quit. SQLite transactions are atomic; the job is marked "interrupted" on
    # the next start.
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
