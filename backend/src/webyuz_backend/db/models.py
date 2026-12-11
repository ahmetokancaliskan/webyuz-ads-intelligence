"""ORM models — Phase 1 subset of the schema in DATABASE_SCHEMA.md.

Conventions
* Primary keys are UUID strings (portable, safe to expose, merge-friendly for SaaS).
* Money is stored as integer micros (same unit as the Google Ads API) together
  with an ISO-4217 currency code. Amounts in different currencies are never summed.
* Timestamps are timezone-aware UTC.
* Google Ads customer IDs are stored as 10-digit strings without dashes.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from webyuz_backend.db.base import Base, new_id, utcnow


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ApplicationSetting(Base):
    __tablename__ = "application_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SecretRef(TimestampMixin, Base):
    """Pointer to a secret held in the OS credential vault. Holds no secret material."""

    __tablename__ = "secret_refs"
    __table_args__ = (UniqueConstraint("kind", "scope"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(64))
    scope: Mapped[str] = mapped_column(String(64), default="global")
    vault_service: Mapped[str] = mapped_column(String(128))
    vault_username: Mapped[str] = mapped_column(String(256))


class GoogleConnection(TimestampMixin, Base):
    """One independently authorised Google account (OAuth grant)."""

    __tablename__ = "google_connections"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','needs_reauth','revoked','error')", name="status_valid"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    google_subject: Mapped[str] = mapped_column(String(255), unique=True)
    email: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str | None] = mapped_column(String(255))
    granted_scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="active")
    refresh_token_ref_id: Mapped[str | None] = mapped_column(
        ForeignKey("secret_refs.id", ondelete="SET NULL")
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(100))
    last_discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    access: Mapped[list[AccountAccess]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )


class GoogleAdsAccount(TimestampMixin, Base):
    """A Google Ads customer, deduplicated by customer_id across all connections."""

    __tablename__ = "google_ads_accounts"
    __table_args__ = (CheckConstraint("length(customer_id) = 10", name="customer_id_len"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(String(10), unique=True)
    resource_name: Mapped[str] = mapped_column(String(64))
    descriptive_name: Mapped[str | None] = mapped_column(String(255))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    time_zone: Mapped[str | None] = mapped_column(String(64))
    is_manager: Mapped[bool] = mapped_column(Boolean, default=False)
    is_test_account: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str | None] = mapped_column(String(32))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # customer.auto_tagging_enabled from the last sync (None = unknown / no campaigns).
    auto_tagging_enabled: Mapped[bool | None] = mapped_column(Boolean)

    access: Mapped[list[AccountAccess]] = relationship(back_populates="account")


class AccountAccess(Base):
    """How a connection reaches an Ads account (directly or through a manager)."""

    __tablename__ = "account_access"
    __table_args__ = (
        UniqueConstraint("connection_id", "ads_account_id", "login_customer_id"),
        Index("ix_account_access_account", "ads_account_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    connection_id: Mapped[str] = mapped_column(
        ForeignKey("google_connections.id", ondelete="CASCADE")
    )
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    # login-customer-id header value needed for this path; NULL = direct access.
    login_customer_id: Mapped[str | None] = mapped_column(String(10))
    access_role: Mapped[str | None] = mapped_column(String(32))
    # Hidden in the manager's UI (customer_client.hidden); still reachable.
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    connection: Mapped[GoogleConnection] = relationship(back_populates="access")
    account: Mapped[GoogleAdsAccount] = relationship(back_populates="access")


class SectorProfile(TimestampMixin, Base):
    __tablename__ = "sector_profiles"

    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    name_tr: Mapped[str] = mapped_column(String(100))
    name_en: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(default=1)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=True)
    # Filled in Phase 3/4 (intent lexicon, negative templates, KPI priorities).
    definition: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Client(TimestampMixin, Base):
    __tablename__ = "clients"
    __table_args__ = (Index("ix_clients_search_key", "search_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    # Turkish-folded copy of name for case/accent-insensitive search (see text.search_key).
    search_key: Mapped[str] = mapped_column(String(200))
    sector_code: Mapped[str | None] = mapped_column(
        ForeignKey("sector_profiles.code", ondelete="SET NULL")
    )
    phone: Mapped[str | None] = mapped_column(String(32))
    website: Mapped[str | None] = mapped_column(String(2048))
    notes: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)

    profile: Mapped[ClientProfile] = relationship(
        back_populates="client", cascade="all, delete-orphan", uselist=False, lazy="joined"
    )
    tags: Mapped[list[Tag]] = relationship(secondary="client_tags", lazy="selectin")


class ClientProfile(TimestampMixin, Base):
    __tablename__ = "client_profiles"

    client_id: Mapped[str] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True
    )
    ads_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="SET NULL"), unique=True
    )
    ga4_property_id: Mapped[str | None] = mapped_column(String(32))
    gtm_container_id: Mapped[str | None] = mapped_column(String(32))
    gbp_location_name: Mapped[str | None] = mapped_column(String(255))
    target_city: Mapped[str | None] = mapped_column(String(100))
    target_districts: Mapped[list[str]] = mapped_column(JSON, default=list)
    service_areas: Mapped[list[str]] = mapped_column(JSON, default=list)
    excluded_areas: Mapped[list[str]] = mapped_column(JSON, default=list)
    monthly_budget_micros: Mapped[int | None] = mapped_column(BigInteger)
    target_cpa_micros: Mapped[int | None] = mapped_column(BigInteger)
    budget_currency: Mapped[str | None] = mapped_column(String(3))
    conversion_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    business_hours: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    services: Mapped[list[str]] = mapped_column(JSON, default=list)

    client: Mapped[Client] = relationship(back_populates="profile")


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    color: Mapped[str | None] = mapped_column(String(16))


class ClientTag(Base):
    __tablename__ = "client_tags"

    client_id: Mapped[str] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[str] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class SyncJob(Base):
    """One unit of Google Ads API work (account sync or discovery).

    ``operations_used`` feeds the rolling 24 h operation budget.
    """

    __tablename__ = "sync_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','succeeded','failed')", name="status_valid"),
        CheckConstraint("kind IN ('account_sync','discovery','diagnostic')", name="kind_valid"),
        Index("ix_sync_jobs_account_queued", "ads_account_id", "queued_at"),
        Index("ix_sync_jobs_finished", "finished_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(20), default="account_sync")
    ads_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    connection_id: Mapped[str | None] = mapped_column(
        ForeignKey("google_connections.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20), default="queued")
    date_from: Mapped[date | None] = mapped_column(Date)
    date_to: Mapped[date | None] = mapped_column(Date)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    operations_used: Mapped[int] = mapped_column(default=0)
    rows_written: Mapped[int] = mapped_column(default=0)
    # Which set of streams the sync read (services/sync.py SYNC_DATA_VERSION).
    data_version: Mapped[int] = mapped_column(default=1, server_default="1")
    error_code: Mapped[str | None] = mapped_column(String(120))
    # Click-quality stream (ADR-028): "ok", "unavailable" (Google rejected the
    # query; the rest of the sync still succeeded) or NULL (not read by this job).
    invalid_clicks_status: Mapped[str | None] = mapped_column(String(16))
    invalid_clicks_error: Mapped[str | None] = mapped_column(String(120))


class Campaign(Base):
    """Latest known campaign attributes (overwritten on every sync)."""

    __tablename__ = "campaigns"
    __table_args__ = (UniqueConstraint("ads_account_id", "campaign_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    campaign_id: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32))
    primary_status: Mapped[str | None] = mapped_column(String(48))
    channel_type: Mapped[str | None] = mapped_column(String(48))
    bidding_strategy_type: Mapped[str | None] = mapped_column(String(48))
    budget_amount_micros: Mapped[int | None] = mapped_column(BigInteger)
    # "yyyy-MM-dd HH:mm:ss" in the account's time zone, as the API returns it.
    start_date_time: Mapped[str | None] = mapped_column(String(19))
    end_date_time: Mapped[str | None] = mapped_column(String(19))
    target_google_search: Mapped[bool | None] = mapped_column(Boolean)
    target_search_network: Mapped[bool | None] = mapped_column(Boolean)
    target_content_network: Mapped[bool | None] = mapped_column(Boolean)
    positive_geo_target_type: Mapped[str | None] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CampaignDailyMetric(Base):
    """Campaign metrics per day (account time zone). Money in account currency micros."""

    __tablename__ = "campaign_daily_metrics"

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    campaign_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0.0)
    conversions_value_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    all_conversions: Mapped[float] = mapped_column(Float, default=0.0)
    # Search campaigns only, as Google reports them (IS floor 0.0999, lost IS cap 0.9001).
    search_impression_share: Mapped[float | None] = mapped_column(Float)
    search_budget_lost_is: Mapped[float | None] = mapped_column(Float)
    search_rank_lost_is: Mapped[float | None] = mapped_column(Float)


class SegmentDailyMetric(Base):
    """Account metrics per day, hour (account time zone) and device."""

    __tablename__ = "segment_daily_metrics"

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    hour: Mapped[int] = mapped_column(primary_key=True)
    device: Mapped[str] = mapped_column(String(16), primary_key=True)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0.0)
    conversions_value_micros: Mapped[int] = mapped_column(BigInteger, default=0)


class InvalidClickDailyMetric(Base):
    """Clicks Google filtered as invalid, per campaign and day (ADR-028).

    ``clicks`` are the non-filtered clicks of the same API row. Google does not
    charge for invalid clicks; nothing here identifies a person or an IP address.
    """

    __tablename__ = "invalid_click_daily_metrics"

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    campaign_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    invalid_clicks: Mapped[int] = mapped_column(BigInteger, default=0)


class LocationDailyMetric(Base):
    """Country-level metrics: user_location_view (targeted / not_targeted) and
    geographic_view (LOCATION_OF_PRESENCE / AREA_OF_INTEREST)."""

    __tablename__ = "location_daily_metrics"

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    view: Mapped[str] = mapped_column(String(16), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    country_criterion_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    dimension: Mapped[str] = mapped_column(String(32), primary_key=True)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0.0)
    conversions_value_micros: Mapped[int] = mapped_column(BigInteger, default=0)


class AdGroup(Base):
    __tablename__ = "ad_groups"
    __table_args__ = (UniqueConstraint("ads_account_id", "ad_group_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    ad_group_id: Mapped[str] = mapped_column(String(20))
    campaign_id: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Keyword(Base):
    """Positive, non-removed keywords (latest attributes)."""

    __tablename__ = "keywords"
    __table_args__ = (UniqueConstraint("ads_account_id", "ad_group_id", "criterion_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    ad_group_id: Mapped[str] = mapped_column(String(20))
    criterion_id: Mapped[str] = mapped_column(String(20))
    campaign_id: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(String(255))
    match_type: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    quality_score: Mapped[int | None] = mapped_column()
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KeywordDailyMetric(Base):
    __tablename__ = "keyword_daily_metrics"

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    ad_group_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    criterion_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0.0)
    conversions_value_micros: Mapped[int] = mapped_column(BigInteger, default=0)


class SearchTermDailyMetric(Base):
    """Search terms as reported by Google (low-volume terms are withheld by Google)."""

    __tablename__ = "search_term_daily_metrics"
    __table_args__ = (Index("ix_search_terms_account_date", "ads_account_id", "date"),)

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    campaign_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    ad_group_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    search_term: Mapped[str] = mapped_column(String(500), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str | None] = mapped_column(String(20))
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0.0)
    conversions_value_micros: Mapped[int] = mapped_column(BigInteger, default=0)


class Ad(Base):
    """Last known state of an ad (snapshot, replaced on every sync)."""

    __tablename__ = "ads"
    __table_args__ = (UniqueConstraint("ads_account_id", "ad_group_id", "ad_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    ad_group_id: Mapped[str] = mapped_column(String(20))
    ad_id: Mapped[str] = mapped_column(String(20))
    campaign_id: Mapped[str] = mapped_column(String(20))
    type: Mapped[str | None] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(20))
    ad_strength: Mapped[str | None] = mapped_column(String(20))
    approval_status: Mapped[str | None] = mapped_column(String(32))
    review_status: Mapped[str | None] = mapped_column(String(32))
    policy_topics: Mapped[list[str]] = mapped_column(JSON, default=list)
    final_urls: Mapped[list[str]] = mapped_column(JSON, default=list)
    headlines: Mapped[list[str]] = mapped_column(JSON, default=list)
    descriptions: Mapped[list[str]] = mapped_column(JSON, default=list)
    path1: Mapped[str | None] = mapped_column(String(32))
    path2: Mapped[str | None] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AdDailyMetric(Base):
    __tablename__ = "ad_daily_metrics"

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    ad_group_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    ad_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    conversions: Mapped[float] = mapped_column(Float, default=0.0)
    conversions_value_micros: Mapped[int] = mapped_column(BigInteger, default=0)


class ConversionAction(Base):
    """Conversion action settings (snapshot). Default value is micros in its own currency."""

    __tablename__ = "conversion_actions"
    __table_args__ = (UniqueConstraint("ads_account_id", "conversion_action_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    conversion_action_id: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20))
    type: Mapped[str | None] = mapped_column(String(64))
    category: Mapped[str | None] = mapped_column(String(48))
    origin: Mapped[str | None] = mapped_column(String(32))
    primary_for_goal: Mapped[bool | None] = mapped_column(Boolean)
    include_in_conversions_metric: Mapped[bool | None] = mapped_column(Boolean)
    counting_type: Mapped[str | None] = mapped_column(String(32))
    default_value_micros: Mapped[int | None] = mapped_column(BigInteger)
    default_currency_code: Mapped[str | None] = mapped_column(String(3))
    always_use_default_value: Mapped[bool | None] = mapped_column(Boolean)
    click_through_lookback_days: Mapped[int | None] = mapped_column()
    view_through_lookback_days: Mapped[int | None] = mapped_column()
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationState(Base):
    """Read state of a derived notification, keyed by its dedup key.

    Notifications themselves are computed from current state (connections,
    sync jobs, budget); only "the user has seen this" is stored.
    """

    __tablename__ = "notification_states"

    dedup_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditRun(Base):
    """One run of the audit engine over one account's synced data (no API calls)."""

    __tablename__ = "audit_runs"
    __table_args__ = (Index("ix_audit_runs_account_started", "ads_account_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    rule_set_version: Mapped[str] = mapped_column(String(64))
    health_score: Mapped[int | None] = mapped_column()
    coverage: Mapped[float] = mapped_column(Float, default=0.0)
    category_scores: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    skipped_rules: Mapped[list[Any]] = mapped_column(JSON, default=list)
    rules_run: Mapped[int] = mapped_column(default=0)


class AuditFinding(Base):
    __tablename__ = "audit_findings"
    __table_args__ = (Index("ix_audit_findings_run", "run_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("audit_runs.id", ondelete="CASCADE"))
    fingerprint: Mapped[str] = mapped_column(String(600))
    rule_id: Mapped[str] = mapped_column(String(16))
    rule_version: Mapped[int] = mapped_column()
    category: Mapped[str] = mapped_column(String(8))
    severity: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[float] = mapped_column(Float)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(520))
    entity_label: Mapped[str] = mapped_column(String(600))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    impact_low_micros: Mapped[int | None] = mapped_column(BigInteger)
    impact_high_micros: Mapped[int | None] = mapped_column(BigInteger)


class FindingState(Base):
    """The user's decision on a finding; survives re-runs (keyed by fingerprint)."""

    __tablename__ = "finding_states"
    __table_args__ = (
        CheckConstraint("status IN ('accepted','rejected','snoozed')", name="finding_state_valid"),
    )

    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    fingerprint: Mapped[str] = mapped_column(String(600), primary_key=True)
    status: Mapped[str] = mapped_column(String(10))
    snooze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AIAnalysis(Base):
    """One AI interpretation of an account's audit run (Phase 4, ADR-020).

    Stores token usage and cost for the monthly budget, and the validated,
    sanitized result. The request text itself is not stored, only its hash.
    """

    __tablename__ = "ai_analyses"
    __table_args__ = (
        Index("ix_ai_analyses_account_created", "ads_account_id", "created_at"),
        Index("ix_ai_analyses_created", "created_at"),
        CheckConstraint("status IN ('succeeded','failed')", name="ai_analysis_status_valid"),
        CheckConstraint("kind IN ('analysis','chat')", name="ai_analysis_kind_valid"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    audit_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("audit_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # analysis = full interpretation (result kept); chat = one chat turn (only usage kept).
    kind: Mapped[str] = mapped_column(String(10), default="analysis")
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10))
    error_code: Mapped[str | None] = mapped_column(String(48))
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    # Of input_tokens: written to / read from the provider's prompt cache.
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    payload_sha256: Mapped[str] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(128))
    # Sanitized AccountAnalysis + local reference maps (F1 -> fingerprint, K1 -> campaign).
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class ChangeRequest(Base):
    """One proposed change to a Google Ads account and its whole life (Phase 5, ADR-022).

    draft -> validated (validate_only passed) -> applying -> applied / failed;
    draft/validated -> rejected; applied -> reverted (by an applied undo request);
    applying at startup -> interrupted (outcome unknown; verify in Google Ads).
    """

    __tablename__ = "change_requests"
    __table_args__ = (
        Index("ix_change_requests_account_created", "ads_account_id", "created_at"),
        CheckConstraint(
            "status IN ('draft','validated','applying','applied','failed','rejected',"
            "'reverted','interrupted')",
            name="change_status_valid",
        ),
        CheckConstraint(
            "action IN ('pause_keyword','enable_keyword','add_campaign_negative',"
            "'remove_campaign_negative')",
            name="change_action_valid",
        ),
        CheckConstraint("origin IN ('user','autopilot')", name="change_origin_valid"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ads_account_id: Mapped[str] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="CASCADE")
    )
    idempotency_key: Mapped[str] = mapped_column(String(36), unique=True, default=new_id)
    action: Mapped[str] = mapped_column(String(32))
    # IDs the action works on (campaign_id / ad_group_id + criterion_id / resource_name).
    target: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Values to set (text, match_type, status).
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    label: Mapped[str] = mapped_column(String(600))
    risk: Mapped[str] = mapped_column(String(10))
    # Who drafted and approved it: the user, or the autopilot within the user's
    # rules (Phase 8, ADR-029).
    origin: Mapped[str] = mapped_column(String(10), default="user", server_default="user")
    status: Mapped[str] = mapped_column(String(12), default="draft")
    finding_fingerprint: Mapped[str | None] = mapped_column(String(600))
    revert_of_id: Mapped[str | None] = mapped_column(
        ForeignKey("change_requests.id", ondelete="SET NULL")
    )
    # Live state read from Google right before validation / apply.
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resource_name: Mapped[str | None] = mapped_column(String(255))
    error_code: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChangeEvent(Base):
    """Append-only history of a change request; also counts its API operations."""

    __tablename__ = "change_events"
    __table_args__ = (
        Index("ix_change_events_change", "change_id"),
        Index("ix_change_events_occurred", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    change_id: Mapped[str] = mapped_column(ForeignKey("change_requests.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    operations: Mapped[int] = mapped_column(default=0)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class SiteAudit(Base):
    """One web site audit run for a client (Phase 6, ADR-023). Findings are kept as
    JSON: they are recomputed per run and only read back whole."""

    __tablename__ = "site_audits"
    __table_args__ = (
        Index("ix_site_audits_client_created", "client_id", "created_at"),
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed')", name="site_audit_status_valid"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    ads_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="SET NULL")
    )
    start_url: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[str] = mapped_column(String(12), default="queued")
    error_code: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requests: Mapped[int] = mapped_column(default=0)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # PageSpeed Insights: requested by the user, results per page and strategy.
    with_pagespeed: Mapped[bool] = mapped_column(Boolean, default=False)
    pagespeed: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # GA4 + Tag Manager summary (Phase 6, ADR-024); migration 0013.
    with_measurement: Mapped[bool] = mapped_column(Boolean, default=False)
    measurement: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    pages: Mapped[list[SitePage]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", order_by="SitePage.position"
    )


class SitePage(Base):
    __tablename__ = "site_pages"
    __table_args__ = (Index("ix_site_pages_audit", "audit_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    audit_id: Mapped[str] = mapped_column(ForeignKey("site_audits.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(default=0)
    source: Mapped[str] = mapped_column(String(8))  # site / ad
    is_home: Mapped[bool] = mapped_column(Boolean, default=False)
    url: Mapped[str] = mapped_column(String(2048))
    final_url: Mapped[str] = mapped_column(String(2048))
    status_code: Mapped[int | None] = mapped_column()
    error_code: Mapped[str | None] = mapped_column(String(120))
    redirects: Mapped[list[str]] = mapped_column(JSON, default=list)
    elapsed_ms: Mapped[int] = mapped_column(default=0)
    bytes: Mapped[int] = mapped_column(default=0)
    facts: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    audit: Mapped[SiteAudit] = relationship(back_populates="pages")


class ReportFile(Base):
    """An exported client report (Phase 6, ADR-025). The file lives in the data
    folder (``reports/``); the row keeps what is needed to list and serve it."""

    __tablename__ = "reports"
    __table_args__ = (
        Index("ix_reports_client_created", "client_id", "created_at"),
        CheckConstraint("format IN ('csv','xlsx','pdf')", name="report_format_valid"),
        CheckConstraint("language IN ('tr','en')", name="report_language_valid"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    ads_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("google_ads_accounts.id", ondelete="SET NULL")
    )
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    language: Mapped[str] = mapped_column(String(2))
    format: Mapped[str] = mapped_column(String(4))
    file_name: Mapped[str] = mapped_column(String(200))
    bytes: Mapped[int] = mapped_column(default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    coverage_complete: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLogEntry(Base):
    """Application-level audit trail (local actions). Ads changes: change_requests/events."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_occurred_at", "occurred_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    actor: Mapped[str] = mapped_column(String(64), default="local_user")
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str | None] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class MetaAdAccount(TimestampMixin, Base):
    """A Meta ad account reachable with the stored system user token (ADR-030).

    ``id`` is Meta's ``act_<account_id>`` node id. ``visible`` is False when the
    latest discovery no longer returned the account; its data is kept.
    """

    __tablename__ = "meta_ad_accounts"
    __table_args__ = (Index("ix_meta_ad_accounts_client", "client_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(24), unique=True)
    name: Mapped[str | None] = mapped_column(String(255))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    time_zone: Mapped[str | None] = mapped_column(String(64))
    account_status: Mapped[int | None] = mapped_column()
    disable_reason: Mapped[int | None] = mapped_column()
    business_name: Mapped[str | None] = mapped_column(String(255))
    client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"))
    visible: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_status: Mapped[str | None] = mapped_column(String(16))
    last_sync_error: Mapped[str | None] = mapped_column(String(120))
    synced_from: Mapped[date | None] = mapped_column(Date)
    synced_to: Mapped[date | None] = mapped_column(Date)


class MetaCampaign(Base):
    """Campaign attributes from the latest Meta sync. Budgets in micros."""

    __tablename__ = "meta_campaigns"

    meta_account_id: Mapped[str] = mapped_column(
        ForeignKey("meta_ad_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    campaign_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(400))
    status: Mapped[str | None] = mapped_column(String(32))
    effective_status: Mapped[str | None] = mapped_column(String(32))
    objective: Mapped[str | None] = mapped_column(String(64))
    daily_budget_micros: Mapped[int | None] = mapped_column(BigInteger)
    lifetime_budget_micros: Mapped[int | None] = mapped_column(BigInteger)


class MetaDailyMetric(Base):
    """Meta insights per day. ``campaign_id`` '' = account-level row (true totals)."""

    __tablename__ = "meta_daily_metrics"

    meta_account_id: Mapped[str] = mapped_column(
        ForeignKey("meta_ad_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    campaign_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    spend_micros: Mapped[int] = mapped_column(BigInteger, default=0)
