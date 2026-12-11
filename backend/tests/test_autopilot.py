"""Phase 8: autopilot within the user's rules (ADR-029). Google is a fake."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from tests.google_harness import Harness
from tests.test_audit import mv, synced
from tests.test_changes import API, CID, live, service
from tests.test_sync import TODAY, sync_tree
from webyuz_backend.db.models import AuditRun, ChangeRequest, GoogleAdsAccount
from webyuz_backend.integrations.google_ads.gateway import AdsError, SearchTermDayRow
from webyuz_backend.services.errors import ServiceError

TERM = "diş hekimi iş ilanı"
TERM2 = "hemşire iş ilanı"


def tree(*terms: str) -> dict[str, Any]:
    t = sync_tree()
    for term in terms:
        t["term_days"][CID].append(
            SearchTermDayRow("11", "101", term, "NONE", TODAY, mv(40, 5, 20.0, 0))
        )
    return {"term_days": t["term_days"]}


def enable(h: Harness, acc: str, **extra: Any) -> None:
    body = {
        "operating_mode": "autopilot",
        "autopilot_rules": ["ST-001"],
        "autopilot_account_ids": [acc],
        **extra,
    }
    r = h.client.patch("/api/v1/settings", json=body)
    assert r.status_code == 200, r.text


def run(h: Harness) -> dict[str, Any]:
    r = h.client.post("/api/v1/autopilot/run")
    assert r.status_code == 200, r.text
    accounts: list[dict[str, Any]] = r.json()["accounts"]
    return accounts[0]


def changes(h: Harness, acc: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = h.client.get(API, params={"account_id": acc}).json()["items"]
    return items


def notification_kinds(h: Harness) -> list[str]:
    return [n["kind"] for n in h.client.get("/api/v1/notifications").json()["items"]]


def test_off_by_default_and_preview_creates_nothing(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    assert h.client.post("/api/v1/autopilot/run").json()["error"]["code"] == "autopilot_off"
    h.client.patch("/api/v1/settings", json={"autopilot_rules": ["ST-001"]})
    h.client.post("/api/v1/audit/run", json={"account_id": acc})
    status = h.client.get("/api/v1/autopilot").json()
    assert status["active"] is False
    row = next(a for a in status["accounts"] if a["account_id"] == acc)
    assert row["enrolled"] is False
    assert [c["entity_label"] for c in row["candidates"]] == [TERM]
    assert changes(h, acc) == []
    assert h.live is None or h.live.calls == []


def test_applies_an_exact_negative_and_records_it(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    out = run(h)  # audits the fresh sync by itself (local only), then acts
    assert out == {"account_id": acc, "applied": 1, "stopped": None, "skipped": None}
    [ch] = changes(h, acc)
    assert ch["origin"] == "autopilot"
    assert ch["status"] == "applied"
    assert ch["params"] == {"text": TERM, "match_type": "EXACT"}
    approved = next(e for e in ch["events"] if e["event"] == "approved")
    assert approved["details"] == {"actor": "autopilot"}
    assert [n.text for n in live(h).negatives[(CID, "11")]] == [TERM]
    assert "autopilot_applied" in notification_kinds(h)
    log = h.client.get("/api/v1/maintenance/audit-log").json()
    assert {"change.applied", "autopilot.applied"} <= {e["action"] for e in log}
    # Nothing is done twice.
    assert run(h)["applied"] == 0
    assert len(changes(h, acc)) == 1


def test_user_undo_is_final(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    run(h)
    [ch] = changes(h, acc)
    undo = h.client.post(f"{API}/{ch['id']}/revert").json()
    h.client.post(f"{API}/{undo['id']}/validate")
    # The user can apply by hand in autopilot mode too.
    assert h.client.post(f"{API}/{undo['id']}/apply").json()["status"] == "applied"
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})  # new data, new audit
    assert run(h)["applied"] == 0
    assert live(h).negatives[(CID, "11")] == []


def test_rejected_finding_and_other_rules_are_left_alone(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc, autopilot_rules=["ST-006"])
    assert run(h)["applied"] == 0  # ST-001 is not delegated
    enable(h, acc)
    accounts = h.client.get("/api/v1/autopilot").json()["accounts"]
    fp = next(a for a in accounts if a["account_id"] == acc)["candidates"][0]["fingerprint"]
    r = h.client.put(
        "/api/v1/audit/findings/state",
        json={"account_id": acc, "fingerprint": fp, "status": "rejected"},
    )
    assert r.status_code == 204
    assert run(h)["applied"] == 0
    assert changes(h, acc) == []


def test_daily_limit(h: Harness) -> None:
    acc = synced(h, tree(TERM, TERM2))
    enable(h, acc, autopilot_daily_limit=1)
    assert run(h)["applied"] == 1
    assert [c["status"] for c in changes(h, acc)] == ["applied"]
    assert run(h)["applied"] == 0
    # A day later the limit is free again and the next finding is handled.
    _, session = service(h)
    session.execute(
        update(ChangeRequest).values(approved_at=datetime.now(UTC) - timedelta(hours=25))
    )
    session.commit()
    session.close()
    assert run(h)["applied"] == 1
    assert len(live(h).negatives[(CID, "11")]) == 2


def test_google_refusal_stops_the_autopilot_for_the_account(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    live(h).fail["add_campaign_negative"] = [AdsError("policy_finding_error:POLICY_FINDING")]
    out = run(h)
    assert out["stopped"] == "policy_finding_error:POLICY_FINDING"
    assert h.client.get("/api/v1/settings").json()["autopilot_account_ids"] == []
    assert "autopilot_stopped" in notification_kinds(h)
    assert live(h).negatives == {}
    assert h.client.post("/api/v1/autopilot/run").json()["accounts"] == []
    # Re-enabling clears the notice and tries again.
    enable(h, acc)
    assert "autopilot_stopped" not in notification_kinds(h)
    assert run(h)["applied"] == 1


def test_apply_failure_after_validation_stops_too(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    live(h).fail["add_campaign_negative:apply"] = [AdsError("internal_error:INTERNAL_ERROR")]
    assert run(h)["stopped"] == "internal_error:INTERNAL_ERROR"
    [ch] = changes(h, acc)
    assert ch["status"] == "failed"


def test_budget_exhausted_is_not_a_failure(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc, ads_daily_operation_budget=50)
    _, session = service(h)
    from webyuz_backend.db.models import SyncJob

    session.add(
        SyncJob(
            kind="discovery", status="succeeded", finished_at=datetime.now(UTC), operations_used=49
        )
    )
    session.commit()
    session.close()
    out = run(h)
    assert out["skipped"] == "operation_budget_exceeded"
    assert out["stopped"] is None
    assert h.client.get("/api/v1/settings").json()["autopilot_account_ids"] == [acc]


def test_stale_data_is_not_acted_on(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    _, session = service(h)
    session.execute(
        update(GoogleAdsAccount).values(last_synced_at=datetime.now(UTC) - timedelta(days=3))
    )
    session.commit()
    session.close()
    assert run(h)["skipped"] == "stale_data"
    assert changes(h, acc) == []


def test_autopilot_cannot_apply_user_or_medium_risk_changes(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    svc, session = service(h)
    phrase = svc.create_negative(acc, "11", "ücretsiz implant", "PHRASE")
    session.commit()
    with pytest.raises(ServiceError) as exc:
        svc.apply(phrase.id, actor="autopilot")
    assert exc.value.code == "autopilot_not_allowed"
    session.close()


def test_new_sync_triggers_a_fresh_audit(h: Harness) -> None:
    acc = synced(h, tree(TERM))
    enable(h, acc)
    run(h)
    _, session = service(h)
    runs = session.scalars(select(AuditRun).where(AuditRun.ads_account_id == acc)).all()
    session.close()
    assert len(runs) == 1
    run(h)  # no new sync: no new audit
    _, session = service(h)
    assert len(session.scalars(select(AuditRun)).all()) == 1
    session.close()


def test_scheduler_runs_the_autopilot_after_each_tick(h: Harness) -> None:
    import threading

    from webyuz_backend.services.scheduler import AutoSyncScheduler

    state = h.client.app.state.webyuz  # type: ignore[attr-defined]
    ran = threading.Event()

    def boom() -> None:
        ran.set()
        raise RuntimeError("contained")

    sched = AutoSyncScheduler(
        state.session_factory,
        state.sync,
        poll_seconds=0.01,
        first_tick_seconds=0.01,
        after_tick=boom,
    )
    sched.start()
    try:
        assert ran.wait(5)
    finally:
        sched.stop()
