"""FastAPI application factory."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from webyuz_backend import __version__
from webyuz_backend.ai.provider import AnthropicProvider, ProviderFactory
from webyuz_backend.api.deps import AppState
from webyuz_backend.api.routes import (
    ai,
    audit,
    changes,
    click_quality,
    clients,
    credentials,
    google,
    maintenance,
    notifications,
    report_exports,
    site_audit,
    sync,
    system,
)
from webyuz_backend.api.routes import autopilot as autopilot_routes
from webyuz_backend.api.routes import diagnostics as diagnostics_routes
from webyuz_backend.api.routes import meta_ads as meta_ads_routes
from webyuz_backend.api.routes import settings as settings_routes
from webyuz_backend.config import Environment, Settings
from webyuz_backend.db import maintenance as db_maintenance
from webyuz_backend.db import migrate
from webyuz_backend.db import recovery as db_recovery
from webyuz_backend.db.engine import create_db_engine, make_session_factory, sqlite_url
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.security.auth import LocalAuthMiddleware, allowed_hosts_for
from webyuz_backend.security.redaction import redact_text
from webyuz_backend.services.autopilot import AutopilotRunner
from webyuz_backend.services.changes import ChangeService
from webyuz_backend.services.errors import ServiceError
from webyuz_backend.services.meta_ads import GatewayFactory, MetaAutoSync, default_gateway_factory
from webyuz_backend.services.scheduler import AutoSyncScheduler, run_each
from webyuz_backend.services.site_audit import HttpFactory, SiteAuditWorker
from webyuz_backend.services.sync import SyncWorker
from webyuz_backend.vault.store import KeyringSecretStore, SecretStore, SecretStoreError
from webyuz_backend.webaudit.safe_http import make_client

log = get_logger("webyuz.app")

API_PREFIX = "/api/v1"


class MigrationFailedError(RuntimeError):
    """Schema upgrade failed; the pre-migration backup was put back."""


def bootstrap_database(settings: Settings) -> Engine:
    """Create dirs, recover a damaged store, apply a staged restore, back up, migrate."""
    settings.ensure_dirs()
    if db_maintenance.apply_pending_restore(settings.db_path, settings.backup_dir):
        log.info("db.restore_applied")
    event = db_recovery.recover_if_corrupt(settings.db_path, settings.backup_dir, settings.data_dir)
    if event is not None:
        log.error(
            "db.corrupt_recovered",
            kind=event.kind,
            quarantined=event.quarantined,
            restored_from=event.restored_from,
        )
    existed = settings.db_path.exists()
    engine = create_db_engine(sqlite_url(settings.db_path))
    current = migrate.current_revision(engine)
    head = migrate.head_revision(engine)
    backup: Path | None = None
    if existed and current is not None and current != head:
        info = db_maintenance.create_backup(
            settings.db_path, settings.backup_dir, label="pre_migration"
        )
        backup = settings.backup_dir / info.name
        log.info("db.pre_migration_backup", backup=info.name, revision=current)
    try:
        migrate.upgrade(engine)
    except Exception as exc:
        engine.dispose()
        if backup is None:
            raise
        db_recovery.roll_back_migration(settings.db_path, backup, settings.data_dir, exc)
        log.error("db.migration_rolled_back", backup=backup.name, error=type(exc).__name__)
        raise MigrationFailedError(f"migration to {head} failed; restored {backup.name}") from exc
    log.info("db.ready", revision=migrate.current_revision(engine))
    _record_recovery(engine, settings)
    return engine


def _record_recovery(engine: Engine, settings: Settings) -> None:
    event = db_recovery.take_pending_event(settings.data_dir)
    if event is None:
        return
    with make_session_factory(engine)() as session:
        AuditLogRepository(session).record(
            "db.recovered",
            entity_type="database",
            details={
                "kind": event.kind,
                "occurred_at": event.occurred_at,
                "quarantined": event.quarantined,
                "restored_from": event.restored_from,
                "detail": event.detail,
            },
        )
        session.commit()


def open_secret_store(settings: Settings) -> tuple[SecretStore | None, str | None]:
    try:
        return KeyringSecretStore(), None
    except SecretStoreError as exc:
        log.warning("vault.unavailable", reason=str(exc))
        return None, str(exc)


def create_app(
    settings: Settings,
    *,
    token: str,
    port: int,
    engine: Engine | None = None,
    secret_store: SecretStore | None = None,
    google_runtime: GoogleRuntime | None = None,
    sync_inline: bool = False,
    start_scheduler: bool = False,
    ai_provider_factory: ProviderFactory | None = None,
    site_http_factory: HttpFactory | None = None,
    site_sleep: Callable[[float], None] | None = None,
    meta_gateway_factory: GatewayFactory | None = None,
) -> FastAPI:
    if engine is None:
        engine = bootstrap_database(settings)
    store_error: str | None = None
    if secret_store is None:
        if settings.environment is Environment.TEST:
            store_error = "no store injected"
        else:
            secret_store, store_error = open_secret_store(settings)

    app = FastAPI(
        title="WebYüz Ads Intelligence — local API",
        version=__version__,
        docs_url="/docs" if settings.is_dev else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.is_dev else None,
    )
    session_factory = make_session_factory(engine)
    runtime = google_runtime or GoogleRuntime()
    interrupted = SyncWorker.mark_interrupted(session_factory)
    if interrupted:
        log.info("sync.interrupted_jobs_closed", count=interrupted)
    with session_factory() as session:
        unknown = ChangeService.mark_interrupted(session)
    if unknown:
        log.warning("changes.interrupted_outcome_unknown", count=unknown)
    SiteAuditWorker.mark_interrupted(session_factory)
    site_worker = SiteAuditWorker(
        session_factory,
        site_http_factory or make_client,
        secret_store,
        settings.keyring_service,
        runtime=runtime,
        inline=sync_inline,
        **({"sleep": site_sleep} if site_sleep else {}),
    )
    worker = SyncWorker(
        session_factory, secret_store, settings.keyring_service, runtime, inline=sync_inline
    )
    autopilot = AutopilotRunner(session_factory, secret_store, settings.keyring_service, runtime)
    meta_factory = meta_gateway_factory or default_gateway_factory
    meta_auto = MetaAutoSync(session_factory, secret_store, settings.keyring_service, meta_factory)
    scheduler = AutoSyncScheduler(
        session_factory, worker, after_tick=run_each(meta_auto.tick, autopilot.tick)
    )
    if start_scheduler:
        scheduler.start()
    app.state.webyuz = AppState(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        secret_store=secret_store,
        secret_store_error=store_error,
        google=runtime,
        sync=worker,
        scheduler=scheduler,
        autopilot=autopilot,
        ai_provider_factory=ai_provider_factory or AnthropicProvider,
        site_audit=site_worker,
        meta_gateway_factory=meta_factory,
        meta_auto_sync=meta_auto,
    )

    for r in (
        system.router,
        settings_routes.router,
        credentials.router,
        clients.router,
        maintenance.router,
        google.router,
        sync.router,
        notifications.router,
        audit.router,
        ai.router,
        changes.router,
        site_audit.router,
        report_exports.router,
        click_quality.router,
        autopilot_routes.router,
        meta_ads_routes.router,
        diagnostics_routes.router,
    ):
        app.include_router(r, prefix=API_PREFIX)

    origins = list(settings.allowed_origins)
    if settings.is_dev:
        origins += ["http://localhost:1420", "http://127.0.0.1:1420"]

    @app.middleware("http")
    async def _log_and_harden(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        log.info(
            "http.request",
            method=request.method,
            path=request.url.path,  # never the query string
            status=response.status_code,
            ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return response

    # Order matters: the last added middleware runs first. CORS must answer
    # preflights before the auth check; auth must run before routing.
    app.add_middleware(
        LocalAuthMiddleware,
        token=token,
        allowed_hosts=allowed_hosts_for(port)
        + (["testserver"] if settings.environment is Environment.TEST else []),
        allowed_origins=origins,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Backup-Passphrase"],
        allow_credentials=False,
        max_age=600,
    )

    @app.exception_handler(ServiceError)
    async def _service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Never echo submitted input back: it may contain secrets.
        details = [
            {
                "loc": list(e.get("loc", ())),
                "type": e.get("type"),
                "msg": redact_text(str(e.get("msg", ""))),
            }
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Geçersiz veri.",
                    "details": details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.error("http.unhandled", error_type=type(exc).__name__, error=redact_text(str(exc)))
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Beklenmeyen hata."}},
        )

    return app
