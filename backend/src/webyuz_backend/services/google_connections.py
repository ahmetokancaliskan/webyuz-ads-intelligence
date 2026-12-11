"""Google account connections: authorization, health, removal, discovery.

Refresh tokens live only in the OS vault. The database keeps a pointer
(``secret_refs``) and the account's stable OpenID ``sub`` for de-duplication.
"""

from __future__ import annotations

import contextlib
import hmac
import threading
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import AccountAccess, GoogleAdsAccount, GoogleConnection
from webyuz_backend.integrations.google_ads.gateway import (
    AdsCredentials,
    AdsError,
    CustomerInfo,
)
from webyuz_backend.integrations.google_auth.flows import AuthFlow, FlowStatus
from webyuz_backend.integrations.google_auth.loopback import LoopbackReceiver
from webyuz_backend.integrations.google_auth.oauth import (
    ADWORDS_SCOPE,
    MEASUREMENT_SCOPES,
    OAuthClient,
    OAuthError,
)
from webyuz_backend.integrations.google_auth.pkce import challenge_s256, new_state, new_verifier
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.secret_refs import SecretRefRepository
from webyuz_backend.schemas.credentials import CredentialKind
from webyuz_backend.services.credentials import CredentialService
from webyuz_backend.services.errors import (
    ConflictError,
    NotFoundError,
    ServiceError,
    UnavailableError,
)
from webyuz_backend.services.sync import (
    BudgetExceededError,
    ensure_budget,
    record_discovery_job,
)
from webyuz_backend.vault.store import SecretStore, SecretStoreError

log = get_logger("webyuz.google")

REFRESH_TOKEN_KIND = "google_refresh_token"  # noqa: S105  # nosec B105 (slot name)


def _scope(connection_id: str) -> str:
    return f"connection:{connection_id}"


@dataclass(frozen=True, slots=True)
class AuthorizationStart:
    flow_id: str
    authorization_url: str
    browser_opened: bool


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    accessible: int
    accounts_total: int
    new_accounts: int
    removed_paths: int
    failed: list[tuple[str, str]]
    operations_used: int


class GoogleConnectionService:
    def __init__(
        self,
        session: Session,
        store: SecretStore | None,
        service_name: str,
        runtime: GoogleRuntime,
    ) -> None:
        self.session = session
        self.store = store
        self.service_name = service_name
        self.runtime = runtime
        self.refs = SecretRefRepository(session)
        self.audit = AuditLogRepository(session)
        self.credentials = CredentialService(session, store, service_name)

    # -- helpers ---------------------------------------------------------
    def _require_store(self) -> SecretStore:
        if self.store is None:
            raise UnavailableError(
                "Güvenli kimlik bilgisi deposu kullanılamıyor.", code="secure_store_unavailable"
            )
        return self.store

    def _oauth_client(self) -> OAuthClient:
        client_id = self.credentials.read_for_internal_use(CredentialKind.GOOGLE_OAUTH_CLIENT_ID)
        secret = self.credentials.read_for_internal_use(CredentialKind.GOOGLE_OAUTH_CLIENT_SECRET)
        if not client_id or not secret:
            raise ConflictError(
                "Önce Ayarlar'dan OAuth istemci kimliği ve gizli anahtarını kaydedin.",
                code="oauth_client_not_configured",
            )
        return OAuthClient(
            client_id,
            secret,
            endpoints=self.runtime.endpoints,
            http_factory=self.runtime.http_factory,
        )

    def get(self, connection_id: str) -> GoogleConnection:
        conn = self.session.get(GoogleConnection, connection_id)
        if conn is None:
            raise NotFoundError("Bağlantı bulunamadı.", code="connection_not_found")
        return conn

    def _refresh_token(self, conn: GoogleConnection) -> str:
        store = self._require_store()
        ref = self.refs.get(REFRESH_TOKEN_KIND, _scope(conn.id))
        token = store.get(ref.vault_service, ref.vault_username) if ref else None
        if not token:
            conn.status = "needs_reauth"
            conn.last_error_code = "refresh_token_missing"
            self.session.commit()  # keep the status even though the request fails
            raise ConflictError(
                "Bu bağlantı için yeniden yetkilendirme gerekiyor.", code="needs_reauth"
            )
        return token

    # -- listing ---------------------------------------------------------
    def list(self) -> list[tuple[GoogleConnection, int]]:
        counts = dict(
            self.session.execute(
                select(
                    AccountAccess.connection_id,
                    func.count(func.distinct(AccountAccess.ads_account_id)),
                ).group_by(AccountAccess.connection_id)
            ).all()
        )
        conns = self.session.scalars(select(GoogleConnection).order_by(GoogleConnection.email))
        return [(c, int(counts.get(c.id, 0))) for c in conns]

    # -- authorization ---------------------------------------------------
    def start_authorization(
        self, session_factory: Callable[[], Session], *, add_measurement_to: str | None = None
    ) -> AuthorizationStart:
        """Connect a Google account, or (``add_measurement_to``) ask an existing
        connection's account for the optional read-only GA4 and Tag Manager scopes."""
        self._require_store()
        oauth = self._oauth_client()
        expected: str | None = None
        hint: str | None = None
        if add_measurement_to is not None:
            target = self.get(add_measurement_to)
            expected, hint = target.google_subject, target.email
        receiver = LoopbackReceiver()
        flow = self.runtime.flows.create(receiver)
        state, verifier = new_state(), new_verifier()
        url = oauth.authorization_url(
            redirect_uri=receiver.redirect_uri,
            state=state,
            code_challenge=challenge_s256(verifier),
            extra_scopes=MEASUREMENT_SCOPES if expected else (),
            login_hint=hint,
        )
        threading.Thread(
            target=_complete_authorization,
            name=f"oauth-flow-{flow.id[:6]}",
            args=(
                flow,
                oauth,
                state,
                verifier,
                session_factory,
                self.store,
                self.service_name,
                self.runtime,
                expected,
            ),
            daemon=True,
        ).start()
        self.audit.record(
            "google_connection.authorize_started",
            entity_type="oauth_flow",
            details={"measurement": expected is not None},
        )
        opened = False
        try:
            opened = bool(self.runtime.open_browser(url))
        except Exception:
            opened = False
        return AuthorizationStart(flow_id=flow.id, authorization_url=url, browser_opened=opened)

    def flow(self, flow_id: str) -> AuthFlow:
        flow = self.runtime.flows.get(flow_id)
        if flow is None:
            raise NotFoundError("Yetkilendirme akışı bulunamadı.", code="flow_not_found")
        return flow

    def cancel_flow(self, flow_id: str) -> None:
        self.flow(flow_id).finish(FlowStatus.CANCELLED, error_code="cancelled")

    # -- health ----------------------------------------------------------
    def check(self, connection_id: str) -> GoogleConnection:
        conn = self.get(connection_id)
        oauth = self._oauth_client()
        token = self._refresh_token(conn)
        conn.last_checked_at = utcnow()
        try:
            result = oauth.refresh(token)
        except OAuthError as exc:
            conn.last_error_code = exc.code
            if exc.needs_reauth:
                conn.status = "needs_reauth"
                self.audit.record(
                    "google_connection.needs_reauth",
                    entity_type="google_connection",
                    entity_id=conn.id,
                    details={"error": exc.code},
                )
            else:
                conn.status = "error"
            return conn
        if result.scopes:
            # The user can withdraw optional scopes in their Google account at any time.
            conn.granted_scopes = list(result.scopes)
        if ADWORDS_SCOPE not in result.scopes and result.scopes:
            conn.status = "needs_reauth"
            conn.last_error_code = "scope_missing"
            return conn
        conn.status = "active"
        conn.last_error_code = None
        return conn

    def access_token(self, connection_id: str) -> tuple[str, tuple[str, ...]]:
        """A short-lived access token and the scopes it carries (for GA4 / Tag Manager
        reads). The token is never stored or logged."""
        conn = self.get(connection_id)
        oauth = self._oauth_client()
        refresh_token = self._refresh_token(conn)
        try:
            result = oauth.refresh(refresh_token)
        except OAuthError as exc:
            conn.last_error_code = exc.code
            if exc.needs_reauth:
                conn.status = "needs_reauth"
            raise ServiceError(
                "Google erişim anahtarı alınamadı.", code=f"oauth:{exc.code}"
            ) from None
        if result.scopes:
            conn.granted_scopes = list(result.scopes)
        return result.access_token, result.scopes

    # -- removal ---------------------------------------------------------
    def remove(self, connection_id: str, *, revoke: bool = True) -> bool:
        """Delete the connection, its vault secret and access paths. Returns revoke success."""
        conn = self.get(connection_id)
        store = self._require_store()
        ref = self.refs.get(REFRESH_TOKEN_KIND, _scope(conn.id))
        revoked = False
        if ref is not None:
            token = store.get(ref.vault_service, ref.vault_username)
            if token and revoke:
                try:
                    self._oauth_client().revoke(token)
                    revoked = True
                except (OAuthError, ServiceError) as exc:
                    log.warning("google.revoke_failed", error=getattr(exc, "code", "unknown"))
            try:
                store.delete(ref.vault_service, ref.vault_username)
            except SecretStoreError as exc:
                raise UnavailableError("Anahtar silinemedi.", code="vault_delete_failed") from exc
            conn.refresh_token_ref_id = None
            self.session.flush()
            self.refs.delete(ref)
        self.session.delete(conn)
        self.audit.record(
            "google_connection.removed",
            entity_type="google_connection",
            entity_id=connection_id,
            details={"revoked": revoked},
        )
        return revoked

    # -- discovery -------------------------------------------------------
    def discover(self, connection_id: str) -> DiscoveryResult:
        conn = self.get(connection_id)
        dev_token = self.credentials.read_for_internal_use(
            CredentialKind.GOOGLE_ADS_DEVELOPER_TOKEN
        )
        if not dev_token:
            raise ConflictError(
                "Önce Ayarlar'dan Google Ads geliştirici jetonunu kaydedin.",
                code="developer_token_not_configured",
            )
        client_id = self.credentials.read_for_internal_use(CredentialKind.GOOGLE_OAUTH_CLIENT_ID)
        secret = self.credentials.read_for_internal_use(CredentialKind.GOOGLE_OAUTH_CLIENT_SECRET)
        if not client_id or not secret:
            raise ConflictError(
                "Önce OAuth istemcisini kaydedin.", code="oauth_client_not_configured"
            )
        refresh_token = self._refresh_token(conn)
        try:
            ensure_budget(self.session, 1)
        except BudgetExceededError:
            raise ConflictError(
                "Günlük Google Ads API işlem bütçesi doldu. Ayarlar'dan bütçeyi kontrol edin.",
                code="operation_budget_exceeded",
            ) from None
        gateway = self.runtime.gateway_factory(
            AdsCredentials(dev_token, client_id, secret, refresh_token)
        )
        try:
            accessible = gateway.list_accessible_customers()
        except AdsError as exc:
            conn.last_error_code = exc.code
            if exc.needs_reauth:
                conn.status = "needs_reauth"
            record_discovery_job(self.session, conn.id, gateway, f"ads:{exc.code}")
            self.session.commit()  # keep the status even though the request fails
            raise ServiceError(
                "Google Ads hesap listesi alınamadı.", code=f"ads:{exc.code}"
            ) from None

        # (customer_id -> info), (customer_id, login_customer_id, hidden) paths
        infos: dict[str, CustomerInfo] = {}
        paths: set[tuple[str, str | None, bool]] = set()
        failed: list[tuple[str, str]] = []
        for cid in accessible:
            try:
                info = gateway.get_customer(cid)
            except AdsError as exc:
                if exc.needs_reauth:
                    conn.status = "needs_reauth"
                    conn.last_error_code = exc.code
                    record_discovery_job(self.session, conn.id, gateway, f"ads:{exc.code}")
                    self.session.commit()
                    raise ServiceError("Google yetkisi geçersiz.", code=f"ads:{exc.code}") from None
                failed.append((cid, exc.code))
                continue
            infos[cid] = info
            paths.add((cid, None, False))
            if info.is_manager:
                try:
                    nodes = gateway.list_customer_clients(cid)
                except AdsError as exc:
                    failed.append((cid, exc.code))
                    continue
                for node in nodes:
                    if node.level == 0:
                        continue
                    infos.setdefault(node.customer.customer_id, node.customer)
                    paths.add((node.customer.customer_id, cid, node.hidden))

        existing_accounts = {
            a.customer_id: a
            for a in self.session.scalars(
                select(GoogleAdsAccount).where(GoogleAdsAccount.customer_id.in_(list(infos)))
            )
        }
        new_accounts = 0
        for cid, info in infos.items():
            acc = existing_accounts.get(cid)
            if acc is None:
                acc = GoogleAdsAccount(customer_id=cid, resource_name=f"customers/{cid}")
                self.session.add(acc)
                existing_accounts[cid] = acc
                new_accounts += 1
            acc.descriptive_name = info.descriptive_name
            acc.currency_code = info.currency_code
            acc.time_zone = info.time_zone
            acc.is_manager = info.is_manager
            acc.is_test_account = info.is_test_account
            acc.status = info.status
        self.session.flush()

        now = utcnow()
        current = {
            (a.account.customer_id, a.login_customer_id): a
            for a in self.session.scalars(
                select(AccountAccess).where(AccountAccess.connection_id == conn.id)
            )
        }
        seen: set[tuple[str, str | None]] = set()
        for cid, login, hidden in sorted(paths, key=lambda p: (p[0], p[1] or "")):
            key = (cid, login)
            if key in seen:
                continue
            seen.add(key)
            row = current.get(key)
            if row is None:
                row = AccountAccess(
                    connection_id=conn.id,
                    ads_account_id=existing_accounts[cid].id,
                    login_customer_id=login,
                )
                self.session.add(row)
            row.hidden = hidden
            row.last_verified_at = now
        removed = 0
        # Only prune when every accessible customer could be read; a partial
        # failure must not silently drop access paths.
        if not failed:
            for key, row in current.items():
                if key not in seen:
                    self.session.delete(row)
                    removed += 1

        conn.last_discovered_at = now
        conn.last_error_code = None if not failed else "partial_discovery"
        record_discovery_job(self.session, conn.id, gateway, None)
        if conn.status != "needs_reauth":
            conn.status = "active"
        self.audit.record(
            "google_connection.discovered",
            entity_type="google_connection",
            entity_id=conn.id,
            details={
                "accessible": len(accessible),
                "accounts": len(infos),
                "new": new_accounts,
                "removed_paths": removed,
                "failed": len(failed),
                "operations": gateway.operations_used,
            },
        )
        return DiscoveryResult(
            accessible=len(accessible),
            accounts_total=len(infos),
            new_accounts=new_accounts,
            removed_paths=removed,
            failed=failed,
            operations_used=gateway.operations_used,
        )


def _complete_authorization(
    flow: AuthFlow,
    oauth: OAuthClient,
    state: str,
    verifier: str,
    session_factory: Callable[[], Session],
    store: SecretStore | None,
    service_name: str,
    runtime: GoogleRuntime,
    expected_subject: str | None = None,
) -> None:
    """Runs on a worker thread: wait for the redirect, exchange, persist.

    ``expected_subject`` is set when adding scopes to an existing connection: a
    different Google account chosen in the browser is refused and nothing is stored
    (no revoke either: revoking would end that account's whole grant).
    """
    result = flow.receiver.wait(runtime.authorization_timeout_s)
    if flow.status is not FlowStatus.PENDING:
        return  # cancelled or superseded
    if result is None:
        flow.finish(FlowStatus.FAILED, error_code="timeout")
        return
    if not result.state or not hmac.compare_digest(result.state, state):
        flow.finish(FlowStatus.FAILED, error_code="state_mismatch")
        return
    if result.error or not result.code:
        code = result.error if result.error and result.error.isascii() else "authorization_failed"
        flow.finish(FlowStatus.FAILED, error_code=code[:64])
        return
    try:
        tokens = oauth.exchange_code(
            code=result.code, code_verifier=verifier, redirect_uri=flow.receiver.redirect_uri
        )
        if ADWORDS_SCOPE not in tokens.scopes:
            _safe_revoke(oauth, tokens.refresh_token or tokens.access_token)
            flow.finish(FlowStatus.FAILED, error_code="scope_not_granted")
            return
        if not tokens.refresh_token:
            flow.finish(FlowStatus.FAILED, error_code="no_refresh_token")
            return
        user = oauth.userinfo(tokens.access_token)
        if expected_subject is not None and not hmac.compare_digest(user.subject, expected_subject):
            flow.finish(FlowStatus.FAILED, error_code="account_mismatch")
            return
    except OAuthError as exc:
        flow.finish(FlowStatus.FAILED, error_code=exc.code)
        return

    if store is None:
        _safe_revoke(oauth, tokens.refresh_token)
        flow.finish(FlowStatus.FAILED, error_code="secure_store_unavailable")
        return
    session = session_factory()
    try:
        conn = session.scalar(
            select(GoogleConnection).where(GoogleConnection.google_subject == user.subject)
        )
        created = conn is None
        if conn is None:
            conn = GoogleConnection(google_subject=user.subject, email=user.email)
            session.add(conn)
            session.flush()
        refs = SecretRefRepository(session)
        username = f"{_scope(conn.id)}:refresh_token"
        store.set(service_name, username, tokens.refresh_token)
        ref = refs.upsert(REFRESH_TOKEN_KIND, _scope(conn.id), service_name, username)
        conn.email = user.email
        conn.granted_scopes = list(tokens.scopes)
        conn.refresh_token_ref_id = ref.id
        conn.status = "active"
        conn.last_error_code = None
        conn.last_checked_at = utcnow()
        AuditLogRepository(session).record(
            "google_connection.authorized",
            entity_type="google_connection",
            entity_id=conn.id,
            details={"created": created},
        )
        session.commit()
        connection_id = conn.id
    except SecretStoreError:
        session.rollback()
        _safe_revoke(oauth, tokens.refresh_token)
        flow.finish(FlowStatus.FAILED, error_code="vault_write_failed")
        return
    except Exception as exc:
        session.rollback()
        log.error("google.authorize_persist_failed", error_type=type(exc).__name__)
        flow.finish(FlowStatus.FAILED, error_code="persist_failed")
        return
    finally:
        session.close()
    # The previous refresh token is simply overwritten, not revoked: at Google,
    # revoking any token of a grant revokes the whole grant, new token included.
    if not flow.finish(FlowStatus.COMPLETED, connection_id=connection_id):
        log.info("google.flow_finished_after_cancel")
    log.info("google.connection_authorized", connection_id=connection_id, created=created)


def _safe_revoke(oauth: OAuthClient, token: str) -> None:
    with contextlib.suppress(OAuthError):
        oauth.revoke(token)
