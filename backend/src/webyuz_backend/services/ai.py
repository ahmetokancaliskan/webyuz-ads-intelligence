"""AI analysis of an account's audit results (Phase 4, ADR-020).

Gates, in order, before any paid call:
1. AI is turned on in Settings (off by default).
2. The provider key is in the OS vault.
3. The account has an audit run to interpret.
4. This month's recorded spend + the call's worst case stays within the
   monthly cap set by the user.
5. Only one analysis runs at a time (keeps the budget check honest).

Every call is started by the user from the UI, after seeing the payload and
the worst-case cost. The model's answer is text only; nothing is applied.
"""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.ai import pricing
from webyuz_backend.ai.analysis import AccountAnalysis, sanitize
from webyuz_backend.ai.payload import Payload, build_payload
from webyuz_backend.ai.provider import (
    AIError,
    AIRequest,
    AIUsageError,
    Effort,
    ProviderFactory,
)
from webyuz_backend.audit.engine import latest_run
from webyuz_backend.db.models import AIAnalysis, AuditFinding, Campaign, GoogleAdsAccount
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.schemas.ai import AIAnalysisOut, AIPreview, AIStatus
from webyuz_backend.schemas.credentials import CredentialKind
from webyuz_backend.services.credentials import CredentialService
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError
from webyuz_backend.services.settings import load_settings
from webyuz_backend.vault.store import SecretStore, SecretStoreError

log = get_logger("webyuz.ai")

PROVIDER = "anthropic"
MODEL = pricing.DEFAULT_MODEL
MAX_OUTPUT_TOKENS = 16_000
EFFORT: Effort = "medium"
HISTORY_LIMIT = 20

_RUN_LOCK = threading.Lock()


def _month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


class AIService:
    def __init__(
        self,
        session: Session,
        store: SecretStore | None,
        service_name: str,
        factory: ProviderFactory,
    ) -> None:
        self.session = session
        self.store = store
        self.service_name = service_name
        self.factory = factory

    # ---- status -------------------------------------------------------------

    def _month_usage(self, now: datetime) -> tuple[int, int]:
        spent, count = self.session.execute(
            select(func.coalesce(func.sum(AIAnalysis.cost_usd_micros), 0), func.count()).where(
                AIAnalysis.created_at >= _month_start(now)
            )
        ).one()
        return int(spent), int(count)

    def _key_configured(self) -> bool:
        overview = CredentialService(self.session, self.store, self.service_name).overview()
        return any(
            i.kind is CredentialKind.ANTHROPIC_API_KEY and i.configured for i in overview.items
        )

    def status(self, now: datetime | None = None) -> AIStatus:
        now = now or datetime.now(UTC)
        settings = load_settings(self.session)
        spent, count = self._month_usage(now)
        return AIStatus(
            provider=PROVIDER,
            model=MODEL,
            enabled=settings.ai_enabled,
            key_configured=self._key_configured(),
            secure_store_available=self.store is not None,
            monthly_budget_usd_micros=settings.ai_monthly_budget_usd * 1_000_000,
            month_spent_usd_micros=spent,
            month_analyses=count,
        )

    # ---- payload ------------------------------------------------------------

    def _payload(self, account_id: str) -> tuple[GoogleAdsAccount, Payload, datetime]:
        account = self.session.get(GoogleAdsAccount, account_id)
        if account is None:
            raise NotFoundError("Hesap bulunamadı.", code="account_not_found")
        run = latest_run(self.session, account_id)
        if run is None:
            raise ServiceError("Bu hesap için önce denetim çalıştırın.", code="ai_no_audit_run")
        settings = load_settings(self.session)
        return account, build_payload(self.session, account, run, settings.language), run.started_at

    def preview(self, account_id: str, now: datetime | None = None) -> AIPreview:
        now = now or datetime.now(UTC)
        _account, payload, audited_at = self._payload(account_id)
        est = pricing.estimate_input_tokens(payload.system, payload.user)
        settings = load_settings(self.session)
        spent, _ = self._month_usage(now)
        assert payload.audit_run_id is not None  # noqa: S101  # nosec B101 (set by build_payload)
        return AIPreview(
            account_id=account_id,
            audit_run_id=payload.audit_run_id,
            audited_at=audited_at,
            system=payload.system,
            user=payload.user,
            estimated_input_tokens=est,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            worst_case_usd_micros=pricing.worst_case_micros(MODEL, est, MAX_OUTPUT_TOKENS),
            remaining_budget_usd_micros=max(0, settings.ai_monthly_budget_usd * 1_000_000 - spent),
        )

    # ---- analysis -----------------------------------------------------------

    def analyze(self, account_id: str, now: datetime | None = None) -> AIAnalysisOut:
        if not _RUN_LOCK.acquire(blocking=False):
            raise ConflictError("Başka bir AI analizi sürüyor.", code="ai_busy")
        try:
            return self._analyze(account_id, now or datetime.now(UTC))
        finally:
            _RUN_LOCK.release()

    def _api_key(self) -> str:
        if self.store is None:
            raise ServiceError(
                "Güvenli kimlik bilgisi deposu kullanılamıyor.", code="secure_store_unavailable"
            )
        try:
            key = CredentialService(
                self.session, self.store, self.service_name
            ).read_for_internal_use(CredentialKind.ANTHROPIC_API_KEY)
        except SecretStoreError as exc:
            raise ServiceError("AI anahtarı okunamadı.", code="ai_key_unreadable") from exc
        if not key:
            raise ServiceError("AI anahtarı ayarlanmamış.", code="ai_key_missing")
        return key

    def _analyze(self, account_id: str, now: datetime) -> AIAnalysisOut:
        settings = load_settings(self.session)
        if not settings.ai_enabled:
            raise ServiceError("AI analizi Ayarlar'da kapalı.", code="ai_disabled")
        account, payload, _ = self._payload(account_id)
        key = self._api_key()

        est = pricing.estimate_input_tokens(payload.system, payload.user)
        worst = pricing.worst_case_micros(MODEL, est, MAX_OUTPUT_TOKENS)
        spent, _ = self._month_usage(now)
        if spent + worst > settings.ai_monthly_budget_usd * 1_000_000:
            raise ServiceError(
                "Bu analiz aylık AI bütçesini aşabilir. Ayarlar'dan bütçeyi artırabilirsiniz.",
                code="ai_budget_exceeded",
            )

        digest = hashlib.sha256((payload.system + "\n" + payload.user).encode()).hexdigest()
        row = AIAnalysis(
            ads_account_id=account.id,
            audit_run_id=payload.audit_run_id,
            created_at=now,
            provider=PROVIDER,
            model=MODEL,
            payload_sha256=digest,
        )
        try:
            provider = self.factory(key)
            response = provider.analyze(
                AIRequest(
                    model=MODEL,
                    system=payload.system,
                    user=payload.user,
                    max_output_tokens=MAX_OUTPUT_TOKENS,
                    effort=EFFORT,
                )
            )
        except AIUsageError as exc:
            row.status, row.error_code = "failed", exc.code
            row.model = exc.model or MODEL
            row.input_tokens, row.output_tokens = exc.input_tokens, exc.output_tokens
            row.cost_usd_micros = pricing.cost_micros(
                row.model, exc.input_tokens, exc.output_tokens
            )
        except AIError as exc:
            row.status, row.error_code = "failed", exc.code
        else:
            cleaned, dropped = sanitize(response.analysis, set(payload.finding_refs))
            row.status = "succeeded"
            row.model = response.model
            row.input_tokens, row.output_tokens = response.input_tokens, response.output_tokens
            row.cost_usd_micros = pricing.cost_micros(
                response.model, response.input_tokens, response.output_tokens
            )
            row.request_id = response.request_id
            row.result = {
                "analysis": cleaned.model_dump(mode="json"),
                "dropped_refs": dropped,
                "finding_refs": self._finding_refs(payload),
                "campaign_refs": payload.campaign_aliases,
            }
        finally:
            del key
        self.session.add(row)
        self.session.flush()
        AuditLogRepository(self.session).record(
            "ai.analysis",
            entity_type="google_ads_account",
            entity_id=account.id,
            details={
                "status": row.status,
                "error_code": row.error_code,
                "model": row.model,
                "input_tokens": row.input_tokens,
                "output_tokens": row.output_tokens,
                "cost_usd_micros": row.cost_usd_micros,
            },
        )
        log.info(
            "ai.analysis",
            status=row.status,
            error_code=row.error_code,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
        )
        return self._out(row)

    def _finding_refs(self, payload: Payload) -> dict[str, dict[str, Any]]:
        fps = set(payload.finding_refs.values())
        by_fp = {
            f.fingerprint: f
            for f in self.session.scalars(
                select(AuditFinding).where(AuditFinding.run_id == payload.audit_run_id)
            )
            if f.fingerprint in fps
        }
        out: dict[str, dict[str, Any]] = {}
        for ref, fp in payload.finding_refs.items():
            f = by_fp.get(fp)
            out[ref] = {
                "fingerprint": fp,
                "rule_id": f.rule_id if f else fp.split("|", 1)[0],
                "entity_label": f.entity_label if f else "",
                "severity": f.severity if f else None,
            }
        return out

    # ---- history ------------------------------------------------------------

    def history(self, account_id: str) -> list[AIAnalysisOut]:
        rows = self.session.scalars(
            select(AIAnalysis)
            .where(AIAnalysis.ads_account_id == account_id)
            .order_by(AIAnalysis.created_at.desc())
            .limit(HISTORY_LIMIT)
        ).all()
        return [self._out(r) for r in rows]

    def _out(self, row: AIAnalysis) -> AIAnalysisOut:
        result = row.result or {}
        campaign_refs: dict[str, str] = result.get("campaign_refs", {})
        names: dict[str, str] = {}
        if campaign_refs:
            for c in self.session.scalars(
                select(Campaign).where(
                    Campaign.ads_account_id == row.ads_account_id,
                    Campaign.campaign_id.in_(campaign_refs.values()),
                )
            ):
                names[c.campaign_id] = c.name
        analysis = result.get("analysis")
        return AIAnalysisOut(
            id=row.id,
            account_id=row.ads_account_id,
            audit_run_id=row.audit_run_id,
            created_at=row.created_at,
            provider=row.provider,
            model=row.model,
            status=row.status,
            error_code=row.error_code,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            cost_usd_micros=row.cost_usd_micros,
            analysis=AccountAnalysis.model_validate(analysis) if analysis else None,
            dropped_refs=int(result.get("dropped_refs", 0)),
            findings=result.get("finding_refs", {}),
            campaigns={alias: names.get(cid, cid) for alias, cid in campaign_refs.items()},
        )
