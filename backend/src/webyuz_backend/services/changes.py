"""Controlled changes to Google Ads accounts (Phase 5, ADR-022).

Life of a change request:

1. **Draft** — created by the user from a finding or by hand. Checked locally:
   only four reversible actions exist; a negative keyword may never block a
   search term that converted in the last 90 days; keyword pauses are capped.
2. **Validate** — the live state is read from Google (the precondition) and the
   exact mutate request is sent with ``validate_only=True``. Nothing changes.
3. **Apply** — only in Assistant mode, only within 15 minutes of a successful
   validation, only once (status guard + idempotency key). The live state is
   read again and must still match what was validated; then the real request is
   sent. The user's click on "approve and apply" is the approval (recorded).
4. **Undo** — an applied change can be reverted by a new request for the
   opposite action, which goes through the same validate / apply steps.

AI output can never create, validate or apply a change request: this module is
only reachable from the user's own actions through the API, and from the
autopilot (``services/autopilot.py``, ADR-029), which may only draft and apply
exact-match negatives within the rules, accounts and daily limit the user set.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from webyuz_backend.audit.engine import latest_run
from webyuz_backend.db.models import (
    AuditFinding,
    Campaign,
    ChangeEvent,
    ChangeRequest,
    GoogleAdsAccount,
    Keyword,
    SearchTermDailyMetric,
)
from webyuz_backend.integrations.google_ads.gateway import AdsError
from webyuz_backend.integrations.google_ads.mutations import AdsMutator
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.schemas.settings import OperatingMode
from webyuz_backend.sectors import contains_phrase
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError
from webyuz_backend.services.settings import load_settings
from webyuz_backend.services.sync import (
    BudgetExceededError,
    ensure_budget,
    load_ads_credentials,
    pick_access_path,
)
from webyuz_backend.text import clean_text, search_key
from webyuz_backend.vault.store import SecretStore

log = get_logger("webyuz.changes")

VALIDATION_TTL = timedelta(minutes=15)
MAX_KEYWORD_PAUSES_24H = 10
MAX_NEGATIVE_CAMPAIGNS = 5
PROTECTION_DAYS = 90
# Google keyword limits: 80 characters, 10 words. Characters Google rejects in keywords.
MAX_KEYWORD_CHARS = 80
MAX_KEYWORD_WORDS = 10
_BAD_CHARS = set("!@%,*=<>;^`|~{}\\")

NEGATIVE_RULES = frozenset({"ST-001", "ST-002", "ST-003", "ST-006", "ST-008"})
PAUSE_RULES = frozenset({"KW-001", "KW-014"})
OPEN = ("draft", "validated")
REVERSE = {
    "pause_keyword": "enable_keyword",
    "enable_keyword": "pause_keyword",
    "add_campaign_negative": "remove_campaign_negative",
    "remove_campaign_negative": "add_campaign_negative",
}

_APPLY_LOCK = threading.Lock()
Origin = Literal["user", "autopilot"]


@dataclass(frozen=True, slots=True)
class _Access:
    mutator: AdsMutator
    customer_id: str
    login: str | None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class ChangeService:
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

    # ---- helpers ------------------------------------------------------------

    def _account(self, account_id: str) -> GoogleAdsAccount:
        account = self.session.get(GoogleAdsAccount, account_id)
        if account is None:
            raise NotFoundError("Hesap bulunamadı.", code="account_not_found")
        if account.is_manager:
            raise ServiceError("Yönetici hesaplarda değişiklik yapılmaz.", code="manager_account")
        return account

    def _get(self, change_id: str) -> ChangeRequest:
        ch = self.session.get(ChangeRequest, change_id)
        if ch is None:
            raise NotFoundError("Değişiklik bulunamadı.", code="change_not_found")
        return ch

    def _event(self, ch: ChangeRequest, event: str, ops: int = 0, **details: Any) -> None:
        self.session.add(ChangeEvent(change_id=ch.id, event=event, operations=ops, details=details))

    def _open_duplicate(self, account_id: str, action: str, target: dict[str, Any]) -> bool:
        rows = self.session.scalars(
            select(ChangeRequest).where(
                ChangeRequest.ads_account_id == account_id,
                ChangeRequest.action == action,
                ChangeRequest.status.in_(OPEN),
            )
        )
        return any(r.target == target for r in rows)

    def _converting_keys(self, account_id: str, now: datetime) -> list[str]:
        since = (now - timedelta(days=PROTECTION_DAYS)).date()
        terms = self.session.scalars(
            select(SearchTermDailyMetric.search_term)
            .where(
                SearchTermDailyMetric.ads_account_id == account_id,
                SearchTermDailyMetric.date >= since,
                SearchTermDailyMetric.conversions > 0,
            )
            .distinct()
        )
        return [search_key(t) for t in terms]

    def _check_pause_limit(self, account_id: str, now: datetime) -> None:
        recent = self.session.scalar(
            select(func.count()).where(
                ChangeRequest.ads_account_id == account_id,
                ChangeRequest.action == "pause_keyword",
                (ChangeRequest.status.in_(OPEN))
                | (ChangeRequest.applied_at >= now - timedelta(hours=24)),
            )
        )
        if int(recent or 0) >= MAX_KEYWORD_PAUSES_24H:
            raise ServiceError(
                "24 saatte en fazla 10 anahtar kelime duraklatılabilir "
                "(toplu duraklatma koruması).",
                code="pause_limit_reached",
            )

    # ---- drafts -------------------------------------------------------------

    def create_negative(
        self,
        account_id: str,
        campaign_id: str,
        text: str,
        match_type: str,
        *,
        fingerprint: str | None = None,
        now: datetime | None = None,
        origin: Origin = "user",
    ) -> ChangeRequest:
        now = now or datetime.now(UTC)
        account = self._account(account_id)
        campaign = self.session.scalar(
            select(Campaign).where(
                Campaign.ads_account_id == account.id, Campaign.campaign_id == campaign_id
            )
        )
        if campaign is None:
            raise NotFoundError("Kampanya bulunamadı.", code="campaign_not_found")
        text = clean_text(text)
        if match_type not in ("EXACT", "PHRASE"):
            raise ServiceError("Eşleme türü tam veya ifade olmalı.", code="invalid_match_type")
        if (
            not text
            or len(text) > MAX_KEYWORD_CHARS
            or len(text.split()) > MAX_KEYWORD_WORDS
            or _BAD_CHARS & set(text)
        ):
            raise ServiceError("Negatif anahtar kelime geçersiz.", code="invalid_keyword_text")
        key = search_key(text)
        converting = self._converting_keys(account.id, now)
        blocked = (
            key in converting
            if match_type == "EXACT"
            else any(contains_phrase(c, (text,)) for c in converting)
        )
        if blocked:
            raise ServiceError(
                "Bu negatif, son 90 günde dönüşüm getiren bir arama terimini engeller.",
                code="converting_term_protected",
            )
        target = {"campaign_id": campaign_id}
        params = {"text": text, "match_type": match_type}
        if any(
            r.params.get("text") and search_key(r.params["text"]) == key
            for r in self.session.scalars(
                select(ChangeRequest).where(
                    ChangeRequest.ads_account_id == account.id,
                    ChangeRequest.action == "add_campaign_negative",
                    ChangeRequest.status.in_(OPEN),
                )
            )
            if r.target == target and r.params.get("match_type") == match_type
        ):
            raise ConflictError("Bu değişiklik zaten taslakta.", code="change_already_open")
        ch = ChangeRequest(
            ads_account_id=account.id,
            action="add_campaign_negative",
            target=target,
            params=params,
            label=f"{text} · {campaign.name}",
            risk="low" if match_type == "EXACT" else "medium",
            origin=origin,
            finding_fingerprint=fingerprint,
            created_at=now,
        )
        self.session.add(ch)
        self.session.flush()
        self._event(ch, "created")
        return ch

    def create_keyword_pause(
        self,
        account_id: str,
        ad_group_id: str,
        criterion_id: str,
        *,
        fingerprint: str | None = None,
        now: datetime | None = None,
    ) -> ChangeRequest:
        now = now or datetime.now(UTC)
        account = self._account(account_id)
        kw = self.session.scalar(
            select(Keyword).where(
                Keyword.ads_account_id == account.id,
                Keyword.ad_group_id == ad_group_id,
                Keyword.criterion_id == criterion_id,
            )
        )
        if kw is None:
            raise NotFoundError("Anahtar kelime bulunamadı.", code="keyword_not_found")
        if kw.status != "ENABLED":
            raise ServiceError("Anahtar kelime zaten etkin değil.", code="keyword_not_enabled")
        target = {"ad_group_id": ad_group_id, "criterion_id": criterion_id}
        if self._open_duplicate(account.id, "pause_keyword", target):
            raise ConflictError("Bu değişiklik zaten taslakta.", code="change_already_open")
        self._check_pause_limit(account.id, now)
        campaign = self.session.scalar(
            select(Campaign).where(
                Campaign.ads_account_id == account.id, Campaign.campaign_id == kw.campaign_id
            )
        )
        ch = ChangeRequest(
            ads_account_id=account.id,
            action="pause_keyword",
            target=target,
            params={"status": "PAUSED", "text": kw.text, "match_type": kw.match_type},
            label=f"{kw.text} · {campaign.name if campaign else kw.campaign_id}",
            risk="medium",
            finding_fingerprint=fingerprint,
            created_at=now,
        )
        self.session.add(ch)
        self.session.flush()
        self._event(ch, "created")
        return ch

    def from_finding(
        self,
        account_id: str,
        fingerprint: str,
        now: datetime | None = None,
        *,
        origin: Origin = "user",
    ) -> list[ChangeRequest]:
        """Drafts for a finding of the latest audit: exact-match negatives in the
        campaigns where the search term appeared, or a keyword pause."""
        now = now or datetime.now(UTC)
        account = self._account(account_id)
        run = latest_run(self.session, account.id)
        finding = (
            self.session.scalar(
                select(AuditFinding).where(
                    AuditFinding.run_id == run.id, AuditFinding.fingerprint == fingerprint
                )
            )
            if run
            else None
        )
        if finding is None or run is None:
            raise NotFoundError("Bulgu son denetimde yok.", code="finding_not_found")
        if finding.rule_id in PAUSE_RULES and finding.entity_type == "keyword":
            if origin != "user":  # the autopilot only adds exact negatives (ADR-029)
                raise ServiceError("Otopilot anahtar kelime duraklatmaz.", code="not_low_risk")
            ad_group_id, _, criterion_id = finding.entity_id.partition("~")
            return [
                self.create_keyword_pause(
                    account.id, ad_group_id, criterion_id, fingerprint=fingerprint, now=now
                )
            ]
        if finding.rule_id in NEGATIVE_RULES and finding.entity_type == "search_term":
            rows = self.session.execute(
                select(SearchTermDailyMetric.search_term, SearchTermDailyMetric.campaign_id)
                .where(
                    SearchTermDailyMetric.ads_account_id == account.id,
                    SearchTermDailyMetric.date >= run.date_from,
                    SearchTermDailyMetric.date <= run.date_to,
                )
                .distinct()
            ).all()
            campaigns = sorted({cid for t, cid in rows if search_key(t) == finding.entity_id})
            if not campaigns:
                raise ServiceError("Terimin kampanyası bulunamadı.", code="term_not_found")
            return [
                self.create_negative(
                    account.id,
                    cid,
                    finding.entity_label,
                    "EXACT",
                    fingerprint=fingerprint,
                    now=now,
                    origin=origin,
                )
                for cid in campaigns[:MAX_NEGATIVE_CAMPAIGNS]
            ]
        raise ServiceError(
            "Bu bulgu için uygulanabilir bir değişiklik yok.", code="no_action_for_rule"
        )

    def reject(self, change_id: str) -> ChangeRequest:
        ch = self._get(change_id)
        if ch.status not in OPEN:
            raise ConflictError("Bu değişiklik artık reddedilemez.", code="change_not_open")
        ch.status = "rejected"
        self._event(ch, "rejected")
        return ch

    def revert(self, change_id: str, now: datetime | None = None) -> ChangeRequest:
        now = now or datetime.now(UTC)
        original = self._get(change_id)
        if original.status != "applied":
            raise ConflictError(
                "Yalnızca uygulanmış değişiklik geri alınabilir.", code="not_applied"
            )
        existing = self.session.scalar(
            select(ChangeRequest).where(
                ChangeRequest.revert_of_id == original.id, ChangeRequest.status.in_(OPEN)
            )
        )
        if existing is not None:
            return existing
        action = REVERSE[original.action]
        target = dict(original.target)
        params = dict(original.params)
        if action == "remove_campaign_negative":
            if not original.resource_name:
                raise ServiceError("Geri alma bilgisi eksik.", code="revert_unavailable")
            target["resource_name"] = original.resource_name
        if action in ("pause_keyword", "enable_keyword"):
            params["status"] = "PAUSED" if action == "pause_keyword" else "ENABLED"
        if action == "pause_keyword":
            self._check_pause_limit(original.ads_account_id, now)
        ch = ChangeRequest(
            ads_account_id=original.ads_account_id,
            action=action,
            target=target,
            params=params,
            label=original.label,
            risk="low",
            finding_fingerprint=original.finding_fingerprint,
            revert_of_id=original.id,
            created_at=now,
        )
        self.session.add(ch)
        self.session.flush()
        self._event(ch, "created", revert_of=original.id)
        return ch

    # ---- Google calls -------------------------------------------------------

    def _access(self, ch: ChangeRequest) -> _Access:
        account = self._account(ch.ads_account_id)
        path = pick_access_path(account)
        if path is None:
            raise ServiceError("Hesaba etkin erişim yok.", code="no_active_access")
        creds = load_ads_credentials(self.session, self.store, self.service_name, path.connection)
        if creds is None:
            raise ServiceError("Google Ads API bilgileri eksik.", code="credentials_missing")
        return _Access(
            self.runtime.mutator_factory(creds), account.customer_id, path.login_customer_id
        )

    def _live_state(self, a: _Access, ch: ChangeRequest) -> dict[str, Any]:
        """Read the target from Google and check the precondition for the action."""
        t, p = ch.target, ch.params
        if ch.action in ("pause_keyword", "enable_keyword"):
            state = a.mutator.keyword_state(
                a.customer_id, a.login, t["ad_group_id"], t["criterion_id"]
            )
            need = "ENABLED" if ch.action == "pause_keyword" else "PAUSED"
            if state is None:
                raise AdsError("precondition:KEYWORD_NOT_FOUND")
            if state.status != need:
                raise AdsError(f"precondition:KEYWORD_{state.status}")
            return {"status": state.status, "text": state.text, "match_type": state.match_type}
        if ch.action == "add_campaign_negative":
            status = a.mutator.campaign_status(a.customer_id, a.login, t["campaign_id"])
            if status not in ("ENABLED", "PAUSED"):
                raise AdsError(f"precondition:CAMPAIGN_{status or 'NOT_FOUND'}")
            key = search_key(p["text"])
            for neg in a.mutator.campaign_negatives(a.customer_id, a.login, t["campaign_id"]):
                if search_key(neg.text) == key and neg.match_type == p["match_type"]:
                    raise AdsError("precondition:NEGATIVE_EXISTS")
            return {"campaign_status": status, "negative_exists": False}
        # remove_campaign_negative
        cid = t["campaign_id"]
        for neg in a.mutator.campaign_negatives(a.customer_id, a.login, cid):
            if neg.resource_name == t["resource_name"]:
                return {"negative_exists": True, "text": neg.text, "match_type": neg.match_type}
        raise AdsError("precondition:NEGATIVE_NOT_FOUND")

    def _mutate(self, a: _Access, ch: ChangeRequest, *, validate_only: bool) -> str:
        t, p = ch.target, ch.params
        if ch.action in ("pause_keyword", "enable_keyword"):
            status: Literal["ENABLED", "PAUSED"] = (
                "PAUSED" if ch.action == "pause_keyword" else "ENABLED"
            )
            return a.mutator.set_keyword_status(
                a.customer_id,
                a.login,
                t["ad_group_id"],
                t["criterion_id"],
                status,
                validate_only=validate_only,
            )
        if ch.action == "add_campaign_negative":
            return a.mutator.add_campaign_negative(
                a.customer_id,
                a.login,
                t["campaign_id"],
                p["text"],
                p["match_type"],
                validate_only=validate_only,
            )
        return a.mutator.remove_campaign_criterion(
            a.customer_id, a.login, t["resource_name"], validate_only=validate_only
        )

    def _budget(self, needed: int) -> None:
        try:
            ensure_budget(self.session, needed)
        except BudgetExceededError:
            raise ServiceError(
                "Günlük Google Ads API işlem bütçesi doldu.", code="operation_budget_exceeded"
            ) from None

    def validate(self, change_id: str, now: datetime | None = None) -> ChangeRequest:
        now = now or datetime.now(UTC)
        ch = self._get(change_id)
        if ch.status not in OPEN:
            raise ConflictError("Bu değişiklik doğrulanamaz.", code="change_not_open")
        a = self._access(ch)
        self._budget(3)
        try:
            ch.before = self._live_state(a, ch)
            self._mutate(a, ch, validate_only=True)
        except AdsError as exc:
            ch.status, ch.error_code, ch.validated_at = "draft", exc.code[:120], None
            self._event(ch, "validation_failed", a.mutator.operations_used, code=exc.code)
            log.info("changes.validation_failed", change_id=ch.id, code=exc.code)
            return ch
        ch.status, ch.error_code, ch.validated_at = "validated", None, now
        self._event(ch, "validated", a.mutator.operations_used)
        return ch

    def apply(
        self, change_id: str, now: datetime | None = None, *, actor: Origin = "user"
    ) -> ChangeRequest:
        if not _APPLY_LOCK.acquire(blocking=False):
            raise ConflictError("Başka bir değişiklik uygulanıyor.", code="apply_busy")
        try:
            return self._apply(change_id, now or datetime.now(UTC), actor)
        finally:
            _APPLY_LOCK.release()

    def _check_actor(self, ch: ChangeRequest, actor: Origin) -> None:
        settings = load_settings(self.session)
        mode = settings.operating_mode
        if actor == "user":
            if mode not in (OperatingMode.ASSISTANT, OperatingMode.AUTOPILOT):
                raise ServiceError(
                    "Değişiklik uygulamak için Ayarlar'da Asistan modunu açın.", code="audit_mode"
                )
            return
        # The autopilot re-checks its whole mandate at the moment of applying.
        if (
            mode is not OperatingMode.AUTOPILOT
            or ch.origin != "autopilot"
            or ch.action != "add_campaign_negative"
            or ch.risk != "low"
            or ch.params.get("match_type") != "EXACT"
            or ch.ads_account_id not in settings.autopilot_account_ids
        ):
            raise ServiceError("Otopilot bu değişikliği uygulayamaz.", code="autopilot_not_allowed")

    def _apply(self, change_id: str, now: datetime, actor: Origin = "user") -> ChangeRequest:
        ch = self._get(change_id)
        self._check_actor(ch, actor)
        if ch.status != "validated" or ch.validated_at is None:
            raise ConflictError("Önce ön doğrulama yapılmalı.", code="not_validated")
        if now - _aware(ch.validated_at) > VALIDATION_TTL:
            raise ConflictError(
                "Ön doğrulama 15 dakikadan eski; yeniden doğrulayın.", code="validation_expired"
            )
        a = self._access(ch)
        self._budget(3)
        # Claim the request exactly once, and persist the claim before calling Google.
        claimed = self.session.execute(
            update(ChangeRequest)
            .where(ChangeRequest.id == ch.id, ChangeRequest.status == "validated")
            .values(status="applying", approved_at=now)
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            raise ConflictError("Bu değişiklik zaten işleniyor.", code="change_not_open")
        self.session.refresh(ch)
        self._event(ch, "approved", actor=actor)
        self.session.commit()

        try:
            live = self._live_state(a, ch)
            if ch.before is not None and live != ch.before:
                raise AdsError("precondition:STATE_CHANGED")
        except AdsError as exc:
            return self._finish_failed(ch, a, "failed", exc.code)
        try:
            resource = self._mutate(a, ch, validate_only=False)
        except AdsError as exc:
            # A transport failure after the request left: Google may or may not have
            # applied it. Never retry blindly; the user re-syncs and checks.
            status = "interrupted" if exc.retryable else "failed"
            return self._finish_failed(ch, a, status, exc.code)
        except Exception:
            self._finish_failed(ch, a, "interrupted", "outcome_unknown")
            self.session.commit()
            raise
        ch.status, ch.applied_at, ch.error_code = "applied", now, None
        ch.resource_name = resource or ch.resource_name
        ch.after = self._expected_after(ch)
        self._event(ch, "applied", a.mutator.operations_used, resource_name=resource)
        self._mirror(ch)
        if ch.revert_of_id:
            original = self.session.get(ChangeRequest, ch.revert_of_id)
            if original is not None and original.status == "applied":
                original.status, original.reverted_at = "reverted", now
                self._event(original, "reverted", by=ch.id)
        AuditLogRepository(self.session).record(
            "change.applied",
            entity_type="change_request",
            entity_id=ch.id,
            details={"action": ch.action, "account": ch.ads_account_id, "actor": actor},
        )
        log.info("changes.applied", change_id=ch.id, action=ch.action)
        return ch

    def _finish_failed(
        self, ch: ChangeRequest, a: _Access, status: str, code: str
    ) -> ChangeRequest:
        ch.status, ch.error_code = status, code[:120]
        self._event(ch, status, a.mutator.operations_used, code=code)
        AuditLogRepository(self.session).record(
            f"change.{status}",
            entity_type="change_request",
            entity_id=ch.id,
            details={"action": ch.action, "code": code},
        )
        log.info("changes.not_applied", change_id=ch.id, status=status, code=code)
        return ch

    @staticmethod
    def _expected_after(ch: ChangeRequest) -> dict[str, Any]:
        if ch.action == "pause_keyword":
            return {"status": "PAUSED"}
        if ch.action == "enable_keyword":
            return {"status": "ENABLED"}
        if ch.action == "add_campaign_negative":
            return {"negative_exists": True}
        return {"negative_exists": False}

    def _mirror(self, ch: ChangeRequest) -> None:
        """Keep the local copy in step until the next sync overwrites it."""
        if ch.action in ("pause_keyword", "enable_keyword"):
            kw = self.session.scalar(
                select(Keyword).where(
                    Keyword.ads_account_id == ch.ads_account_id,
                    Keyword.ad_group_id == ch.target["ad_group_id"],
                    Keyword.criterion_id == ch.target["criterion_id"],
                )
            )
            if kw is not None:
                kw.status = "PAUSED" if ch.action == "pause_keyword" else "ENABLED"

    # ---- reads --------------------------------------------------------------

    def list_changes(self, account_id: str | None, limit: int = 200) -> Sequence[ChangeRequest]:
        stmt = select(ChangeRequest).order_by(ChangeRequest.created_at.desc()).limit(limit)
        if account_id:
            stmt = stmt.where(ChangeRequest.ads_account_id == account_id)
        return self.session.scalars(stmt).all()

    def events(self, change_ids: Sequence[str]) -> dict[str, list[ChangeEvent]]:
        out: dict[str, list[ChangeEvent]] = {i: [] for i in change_ids}
        if not change_ids:
            return out
        self.session.flush()  # the session does not autoflush
        for e in self.session.scalars(
            select(ChangeEvent)
            .where(ChangeEvent.change_id.in_(change_ids))
            .order_by(ChangeEvent.occurred_at)
        ):
            out[e.change_id].append(e)
        return out

    @staticmethod
    def mark_interrupted(session: Session) -> int:
        """At startup: a change left 'applying' has an unknown outcome."""
        rows = session.scalars(
            select(ChangeRequest).where(ChangeRequest.status == "applying")
        ).all()
        for ch in rows:
            ch.status, ch.error_code = "interrupted", "outcome_unknown"
            session.add(ChangeEvent(change_id=ch.id, event="interrupted"))
        session.commit()
        return len(rows)
