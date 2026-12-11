"""Phase 7 load baseline: many accounts with a year of synced data.

Default (CI) scale is small so the suite stays fast; the documented numbers
in TESTING.md come from ``WEBYUZ_PERF_SCALE=full`` (30 accounts, 365 days of
campaign data and 90 days of keyword / search-term / ad data, ~1M rows).
Ceilings are generous regression guards, not performance claims.
"""

from __future__ import annotations

import os
import random
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import insert

import webyuz_backend.audit.rules  # noqa: F401  (registers the audit rules)
from webyuz_backend.app import bootstrap_database
from webyuz_backend.audit.engine import run_audit
from webyuz_backend.config import Settings
from webyuz_backend.db import maintenance, recovery
from webyuz_backend.db.engine import make_session_factory
from webyuz_backend.db.models import (
    AccountAccess,
    AdDailyMetric,
    Campaign,
    CampaignDailyMetric,
    Client,
    ClientProfile,
    GoogleAdsAccount,
    GoogleConnection,
    Keyword,
    KeywordDailyMetric,
    SearchTermDailyMetric,
    SyncJob,
)
from webyuz_backend.reports.builder import build_report
from webyuz_backend.reports.render import to_pdf, to_xlsx
from webyuz_backend.services.reports import (
    accounts_overview,
    campaign_report,
    keyword_report,
    search_term_report,
)
from webyuz_backend.text import search_key

FULL = os.environ.get("WEBYUZ_PERF_SCALE") == "full"
ACCOUNTS = 30 if FULL else 3
CAMPAIGN_DAYS = 365 if FULL else 120
DETAIL_DAYS = 90 if FULL else 30
CAMPAIGNS, KEYWORDS, TERMS, ADS = 10, 100, 200, 20
TODAY = date(2026, 12, 10)


def _seed(settings: Settings) -> tuple[Any, list[str], dict[str, int]]:
    rnd = random.Random(7)  # noqa: S311  (synthetic test data)
    engine = bootstrap_database(settings)
    sf = make_session_factory(engine)
    counts = {"campaign": 0, "keyword": 0, "term": 0, "ad": 0}
    ids: list[str] = []
    with sf() as s:
        conn = GoogleConnection(google_subject="perf", email="perf@example.com")
        s.add(conn)
        s.flush()
        for a in range(ACCOUNTS):
            acc = GoogleAdsAccount(
                customer_id=f"{1000000000 + a}",
                resource_name=f"customers/{1000000000 + a}",
                descriptive_name=f"Hesap {a:02d}",
                currency_code="TRY" if a % 3 else "EUR",
                time_zone="Europe/Istanbul",
                status="ENABLED",
                auto_tagging_enabled=True,
                last_synced_at=datetime(2026, 12, 10, 23, 0, tzinfo=UTC),
            )
            s.add(acc)
            s.flush()
            s.add(AccountAccess(connection_id=conn.id, ads_account_id=acc.id))
            ids.append(acc.id)
            name = f"Müşteri {a:02d}"
            s.add(
                Client(
                    name=name,
                    search_key=search_key(name),
                    profile=ClientProfile(ads_account_id=acc.id),
                )
            )
            s.add(
                SyncJob(
                    ads_account_id=acc.id,
                    status="succeeded",
                    date_from=TODAY - timedelta(days=CAMPAIGN_DAYS - 1),
                    date_to=TODAY,
                    data_version=2,
                )
            )
            for c in range(CAMPAIGNS):
                s.add(
                    Campaign(
                        ads_account_id=acc.id,
                        campaign_id=str(c + 1),
                        name=f"Kampanya {c}",
                        status="ENABLED",
                        channel_type="SEARCH",
                        budget_amount_micros=500_000_000,
                    )
                )
            for k in range(KEYWORDS):
                s.add(
                    Keyword(
                        ads_account_id=acc.id,
                        ad_group_id=str(k % 20 + 1),
                        criterion_id=str(k + 1),
                        campaign_id=str(k % CAMPAIGNS + 1),
                        text=f"diş implant {k}",
                        match_type="PHRASE",
                        status="ENABLED",
                        quality_score=rnd.randint(1, 10),
                    )
                )
            s.flush()

            def bulk(model: Any, rows: list[dict[str, Any]]) -> None:
                for i in range(0, len(rows), 5000):
                    s.execute(insert(model), rows[i : i + 5000])

            def metric() -> dict[str, Any]:
                clicks = rnd.randint(0, 40)
                return {
                    "impressions": clicks * rnd.randint(8, 30),
                    "clicks": clicks,
                    "cost_micros": clicks * rnd.randint(2, 9) * 1_000_000,
                    "conversions": float(rnd.randint(0, 3)),
                    "conversions_value_micros": 0,
                }

            rows: list[dict[str, Any]] = []
            for d in range(CAMPAIGN_DAYS):
                day = TODAY - timedelta(days=d)
                for c in range(CAMPAIGNS):
                    rows.append(
                        {"ads_account_id": acc.id, "campaign_id": str(c + 1), "date": day}
                        | metric()
                        | {"all_conversions": 0.0}
                    )
            bulk(CampaignDailyMetric, rows)
            counts["campaign"] += len(rows)
            kw, st, ad = [], [], []
            for d in range(DETAIL_DAYS):
                day = TODAY - timedelta(days=d)
                for k in range(KEYWORDS):
                    kw.append(
                        {
                            "ads_account_id": acc.id,
                            "ad_group_id": str(k % 20 + 1),
                            "criterion_id": str(k + 1),
                            "date": day,
                        }
                        | metric()
                    )
                for t in range(TERMS):
                    st.append(
                        {
                            "ads_account_id": acc.id,
                            "campaign_id": str(t % CAMPAIGNS + 1),
                            "ad_group_id": str(t % 20 + 1),
                            "search_term": f"implant fiyatları {t} ankara",
                            "date": day,
                            "status": "NONE",
                        }
                        | metric()
                    )
                for x in range(ADS):
                    ad.append(
                        {
                            "ads_account_id": acc.id,
                            "ad_group_id": str(x + 1),
                            "ad_id": str(x + 1),
                            "date": day,
                        }
                        | metric()
                    )
            bulk(KeywordDailyMetric, kw)
            bulk(SearchTermDailyMetric, st)
            bulk(AdDailyMetric, ad)
            counts["keyword"] += len(kw)
            counts["term"] += len(st)
            counts["ad"] += len(ad)
            s.commit()
    return engine, ids, counts


def _ms(fn: Callable[[], object]) -> tuple[float, object]:
    t0 = time.perf_counter()
    out = fn()
    return (time.perf_counter() - t0) * 1000, out


def test_load_baseline(settings: Settings) -> None:
    t0 = time.perf_counter()
    engine, ids, counts = _seed(settings)
    seed_s = time.perf_counter() - t0
    sf = make_session_factory(engine)
    year_from = TODAY - timedelta(days=CAMPAIGN_DAYS - 1)
    month_from = TODAY - timedelta(days=29)
    timings: dict[str, float] = {}
    with sf() as s:
        timings["overview_all_accounts_30d"], ov = _ms(
            lambda: accounts_overview(s, month_from, TODAY)
        )
        assert len(ov.accounts) == ACCOUNTS  # type: ignore[attr-defined]
        acc = ids[-1]
        timings["campaigns_full_range"], _ = _ms(lambda: campaign_report(s, acc, year_from, TODAY))
        timings["keywords_30d"], _ = _ms(lambda: keyword_report(s, acc, month_from, TODAY))
        timings["search_terms_30d_top500"], _ = _ms(
            lambda: search_term_report(s, acc, month_from, TODAY)
        )
        timings["search_terms_30d_query"], _ = _ms(
            lambda: search_term_report(s, acc, month_from, TODAY, query="ankara 19")
        )
        now = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
        timings["audit_run"], _ = _ms(lambda: run_audit(s, acc, now))
        s.commit()
        client_id = s.query(Client).filter(Client.name == f"Müşteri {ACCOUNTS - 1:02d}").one().id
        timings["report_build"], data = _ms(
            lambda: build_report(s, client_id, month_from, TODAY, "tr")
        )
        timings["report_pdf"], _ = _ms(lambda: to_pdf(data))  # type: ignore[arg-type]
        timings["report_xlsx"], _ = _ms(lambda: to_xlsx(data))  # type: ignore[arg-type]
    engine.dispose()
    timings["startup_quick_check"], healthy = _ms(lambda: recovery.is_healthy(settings.db_path))
    assert healthy
    timings["backup_create"], _ = _ms(
        lambda: maintenance.create_backup(settings.db_path, settings.backup_dir)
    )
    size_mb = settings.db_path.stat().st_size / 1e6
    rows = sum(counts.values())
    print(
        f"\n[perf] scale={'full' if FULL else 'small'} accounts={ACCOUNTS} rows={rows} "
        f"db={size_mb:.1f}MB seed={seed_s:.1f}s"
    )
    for k, v in timings.items():
        print(f"[perf] {k}={v:.0f}ms")
    # Regression ceilings (generous: CI machines vary).
    assert timings["overview_all_accounts_30d"] < 5000
    assert timings["campaigns_full_range"] < 3000
    assert timings["search_terms_30d_top500"] < 5000
    assert timings["audit_run"] < 20000
    assert timings["report_pdf"] < 10000
    assert timings["startup_quick_check"] < 15000
