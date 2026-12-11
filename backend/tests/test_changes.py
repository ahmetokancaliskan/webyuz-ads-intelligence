"""Phase 5: controlled changes (ADR-022). Google is a fake; nothing leaves the process."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from tests.google_harness import SERVICE, FakeAdsLive, Harness
from tests.test_audit import by_rule, mv, run, synced
from tests.test_sync import TODAY, sync_tree
from webyuz_backend.db.models import ChangeEvent, ChangeRequest, Keyword
from webyuz_backend.integrations.google_ads.gateway import AdsError, KeywordRow, SearchTermDayRow
from webyuz_backend.services.changes import ChangeService
from webyuz_backend.services.errors import ServiceError
from webyuz_backend.services.sync import operations_used_24h

API = "/api/v1/changes"
CID = "2222222222"


def job_tree() -> dict[str, Any]:
    tree = sync_tree()
    tree["term_days"][CID].append(
        SearchTermDayRow("11", "101", "diş hekimi iş ilanı", "NONE", TODAY, mv(40, 5, 20.0, 0))
    )
    return {"term_days": tree["term_days"]}


def audited(h: Harness, tree: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    acc = synced(h, tree if tree is not None else job_tree())
    return acc, by_rule(run(h, acc))


def assistant(h: Harness) -> None:
    r = h.client.patch("/api/v1/settings", json={"operating_mode": "assistant"})
    assert r.status_code == 200, r.text


def live(h: Harness) -> FakeAdsLive:
    if h.live is None:
        h.live = FakeAdsLive(h.tree)
    return h.live


def err(r: Any) -> str:
    code: str = r.json()["error"]["code"]
    return code


def service(h: Harness) -> tuple[ChangeService, Any]:
    state = h.client.app.state.webyuz  # type: ignore[attr-defined]
    session = state.session_factory()
    return ChangeService(session, h.store, SERVICE, h.runtime), session


def propose_job_negative(h: Harness) -> tuple[str, dict[str, Any]]:
    acc, rules = audited(h)
    fp = rules["ST-001"][0]["fingerprint"]
    r = h.client.post(f"{API}/from-finding", json={"account_id": acc, "fingerprint": fp})
    assert r.status_code == 200, r.text
    drafts = r.json()
    assert len(drafts) == 1
    return acc, drafts[0]


def test_negative_lifecycle_validate_approve_apply_and_undo(h: Harness) -> None:
    acc, ch = propose_job_negative(h)
    assert ch["action"] == "add_campaign_negative"
    assert ch["status"] == "draft"
    assert ch["params"] == {"text": "diş hekimi iş ilanı", "match_type": "EXACT"}
    assert ch["target"] == {"campaign_id": "11"}
    assert ch["risk"] == "low"
    assert live(h).calls == []  # a draft never talks to Google

    v = h.client.post(f"{API}/{ch['id']}/validate").json()
    assert v["status"] == "validated"
    assert v["before"] == {"campaign_status": "ENABLED", "negative_exists": False}
    assert v["validation_expires_at"] is not None
    assert live(h).calls == [
        ("add_campaign_negative", CID, "11", "diş hekimi iş ilanı", "EXACT", True)
    ]
    assert live(h).negatives == {}  # validate_only changed nothing

    # Audit (read-only) mode: applying is refused even after a valid check.
    r = h.client.post(f"{API}/{ch['id']}/apply")
    assert r.status_code == 400
    assert err(r) == "audit_mode"
    assert live(h).negatives == {}

    assistant(h)
    a = h.client.post(f"{API}/{ch['id']}/apply").json()
    assert a["status"] == "applied"
    assert a["after"] == {"negative_exists": True}
    assert [e["event"] for e in a["events"]] == ["created", "validated", "approved", "applied"]
    negs = live(h).negatives[(CID, "11")]
    assert [n.text for n in negs] == ["diş hekimi iş ilanı"]
    assert live(h).calls[-1][-1] is False  # exactly one real mutate
    assert sum(1 for c in live(h).calls if c[-1] is False) == 1

    # Applying twice is impossible.
    again = h.client.post(f"{API}/{ch['id']}/apply")
    assert again.status_code == 409

    audit_log = h.client.get("/api/v1/maintenance/audit-log").json()
    assert any(e["action"] == "change.applied" for e in audit_log)

    # Undo goes through the same validate / apply steps.
    u = h.client.post(f"{API}/{ch['id']}/revert").json()
    assert u["action"] == "remove_campaign_negative"
    assert u["revert_of_id"] == ch["id"]
    assert u["target"]["resource_name"] == negs[0].resource_name
    assert h.client.post(f"{API}/{ch['id']}/revert").json()["id"] == u["id"]  # no duplicates
    assert h.client.post(f"{API}/{u['id']}/validate").json()["status"] == "validated"
    assert h.client.post(f"{API}/{u['id']}/apply").json()["status"] == "applied"
    assert live(h).negatives[(CID, "11")] == []
    items = {c["id"]: c for c in h.client.get(API, params={"account_id": acc}).json()["items"]}
    assert items[ch["id"]]["status"] == "reverted"
    assert items[ch["id"]]["reverted_at"] is not None


def test_operations_count_toward_the_daily_api_budget(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    _, session = service(h)
    before = operations_used_24h(session)
    h.client.post(f"{API}/{ch['id']}/validate")
    session.expire_all()
    assert operations_used_24h(session) == before + 3  # status + negatives + validate_only
    session.close()


def test_budget_exhausted_blocks_validation(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    h.client.patch("/api/v1/settings", json={"ads_daily_operation_budget": 50})
    _, session = service(h)
    left = 50 - operations_used_24h(session)
    session.add(ChangeEvent(change_id=ch["id"], event="other", operations=left - 2))
    session.commit()
    session.close()
    r = h.client.post(f"{API}/{ch['id']}/validate")
    assert err(r) == "operation_budget_exceeded"
    assert live(h).calls == []


def test_converting_terms_are_protected_from_negatives(h: Harness) -> None:
    acc, _ = audited(h)
    for text, match in (("diş implantı fiyat", "EXACT"), ("implantı fiyat", "PHRASE")):
        r = h.client.post(
            f"{API}/negative",
            json={"account_id": acc, "campaign_id": "11", "text": text, "match_type": match},
        )
        assert r.status_code == 400, text
        assert err(r) == "converting_term_protected"
    ok = h.client.post(
        f"{API}/negative",
        json={"account_id": acc, "campaign_id": "11", "text": "kariyer", "match_type": "PHRASE"},
    )
    assert ok.status_code == 200
    assert ok.json()["risk"] == "medium"  # phrase negatives block more


@pytest.mark.parametrize("text", ["a" * 81, " ".join(["k"] * 11), "iş ilanı!", "x;drop"])
def test_invalid_negative_text_is_rejected(h: Harness, text: str) -> None:
    acc, _ = audited(h)
    r = h.client.post(
        f"{API}/negative", json={"account_id": acc, "campaign_id": "11", "text": text}
    )
    assert r.status_code in (400, 422)


def test_duplicate_open_changes_are_refused(h: Harness) -> None:
    acc, ch = propose_job_negative(h)
    fp = ch["finding_fingerprint"]
    r = h.client.post(f"{API}/from-finding", json={"account_id": acc, "fingerprint": fp})
    assert r.status_code == 409
    assert h.client.post(f"{API}/{ch['id']}/reject").json()["status"] == "rejected"
    # Rejected changes cannot be validated, and a new draft is allowed again.
    assert h.client.post(f"{API}/{ch['id']}/validate").status_code == 409
    r2 = h.client.post(f"{API}/from-finding", json={"account_id": acc, "fingerprint": fp})
    assert r2.status_code == 200


def test_validation_failure_returns_to_draft_with_reason(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    live(h).fail["add_campaign_negative"] = [AdsError("policy_finding_error:POLICY_FINDING")]
    v = h.client.post(f"{API}/{ch['id']}/validate").json()
    assert v["status"] == "draft"
    assert v["error_code"] == "policy_finding_error:POLICY_FINDING"
    assert v["events"][-1]["event"] == "validation_failed"
    assistant(h)
    assert err(h.client.post(f"{API}/{ch['id']}/apply")) == "not_validated"


def test_validation_expires_after_fifteen_minutes(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    assistant(h)
    h.client.post(f"{API}/{ch['id']}/validate")
    svc, session = service(h)
    later = datetime.now(UTC) + timedelta(minutes=16)
    with pytest.raises(ServiceError) as exc:
        svc.apply(ch["id"], now=later)
    assert exc.value.code == "validation_expired"
    session.close()
    assert sum(1 for c in live(h).calls if c[-1] is False) == 0


def test_state_changed_in_google_after_validation_blocks_apply(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    assistant(h)
    h.client.post(f"{API}/{ch['id']}/validate")
    live(h).campaign_status[(CID, "11")] = "PAUSED"  # someone paused it in Google Ads
    a = h.client.post(f"{API}/{ch['id']}/apply").json()
    assert a["status"] == "failed"
    assert a["error_code"] == "precondition:STATE_CHANGED"
    assert live(h).negatives == {}


def test_negative_already_in_google_fails_the_precondition(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    from webyuz_backend.integrations.google_ads.mutations import NegativeKeyword

    live(h).negatives[(CID, "11")] = [
        NegativeKeyword(f"customers/{CID}/campaignCriteria/11~1", "DİŞ HEKİMİ İŞ İLANI", "EXACT")
    ]
    v = h.client.post(f"{API}/{ch['id']}/validate").json()
    assert v["status"] == "draft"
    assert v["error_code"] == "precondition:NEGATIVE_EXISTS"


def test_transport_failure_during_apply_is_marked_outcome_unknown(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    assistant(h)
    h.client.post(f"{API}/{ch['id']}/validate")
    live(h).fail["add_campaign_negative:apply"] = [AdsError("network_error", retryable=True)]
    a = h.client.post(f"{API}/{ch['id']}/apply").json()
    assert a["status"] == "interrupted"
    assert a["error_code"] == "network_error"
    # Never retried automatically, and cannot be re-applied.
    assert h.client.post(f"{API}/{ch['id']}/apply").status_code == 409


def test_unfinished_apply_is_closed_at_startup(h: Harness) -> None:
    _, ch = propose_job_negative(h)
    _, session = service(h)
    row = session.get(ChangeRequest, ch["id"])
    assert row is not None
    row.status = "applying"
    session.commit()
    assert ChangeService.mark_interrupted(session) == 1
    session.expire_all()
    row = session.get(ChangeRequest, ch["id"])
    assert row is not None
    assert (row.status, row.error_code) == ("interrupted", "outcome_unknown")
    events = session.scalars(select(ChangeEvent).where(ChangeEvent.change_id == row.id)).all()
    assert events[-1].event == "interrupted"
    session.close()


def _many_keywords() -> dict[str, Any]:
    tree = sync_tree()
    for i in range(12):
        tree["keywords"][CID].append(
            KeywordRow("101", str(6000 + i), "11", f"implant {i}", "PHRASE", "ENABLED", None)
        )
    return {"keywords": tree["keywords"]}


def test_keyword_pause_from_finding_and_mass_pause_limit(h: Harness) -> None:
    acc, rules = audited(h, _many_keywords())
    unseen = [f for f in rules["KW-014"] if f["entity_id"].startswith("101~60")]
    assert len(unseen) == 12
    first = h.client.post(
        f"{API}/from-finding", json={"account_id": acc, "fingerprint": unseen[0]["fingerprint"]}
    ).json()[0]
    assert first["action"] == "pause_keyword"
    assert first["risk"] == "medium"
    for f in unseen[1:10]:
        r = h.client.post(
            f"{API}/from-finding", json={"account_id": acc, "fingerprint": f["fingerprint"]}
        )
        assert r.status_code == 200
    r = h.client.post(
        f"{API}/from-finding", json={"account_id": acc, "fingerprint": unseen[10]["fingerprint"]}
    )
    assert r.status_code == 400
    assert err(r) == "pause_limit_reached"

    assistant(h)
    assert h.client.post(f"{API}/{first['id']}/validate").json()["status"] == "validated"
    applied = h.client.post(f"{API}/{first['id']}/apply").json()
    assert applied["status"] == "applied"
    assert applied["before"]["status"] == "ENABLED"
    ag, crit = first["target"]["ad_group_id"], first["target"]["criterion_id"]
    assert live(h).keyword_status[(CID, ag, crit)] == "PAUSED"
    _, session = service(h)  # the local copy mirrors the change until the next sync
    kw = session.scalar(
        select(Keyword).where(Keyword.ads_account_id == acc, Keyword.criterion_id == crit)
    )
    assert kw is not None
    assert kw.status == "PAUSED"
    session.close()
    undo = h.client.post(f"{API}/{first['id']}/revert").json()
    assert undo["action"] == "enable_keyword"


def test_keyword_changed_in_google_fails_validation(h: Harness) -> None:
    acc, rules = audited(h, _many_keywords())
    f = next(f for f in rules["KW-014"] if f["entity_id"] == "101~6000")
    ch = h.client.post(
        f"{API}/from-finding", json={"account_id": acc, "fingerprint": f["fingerprint"]}
    ).json()[0]
    live(h).keyword_status[(CID, "101", "6000")] = "REMOVED"
    v = h.client.post(f"{API}/{ch['id']}/validate").json()
    assert (v["status"], v["error_code"]) == ("draft", "precondition:KEYWORD_REMOVED")


def test_findings_without_a_safe_action_are_refused(h: Harness) -> None:
    acc, rules = audited(h)
    r = h.client.post(
        f"{API}/from-finding",
        json={"account_id": acc, "fingerprint": rules["CNV-004"][0]["fingerprint"]},
    )
    assert r.status_code == 400
    assert err(r) == "no_action_for_rule"
    r = h.client.post(f"{API}/from-finding", json={"account_id": acc, "fingerprint": "nope"})
    assert r.status_code == 404


def test_manager_accounts_are_never_changed(h: Harness) -> None:
    acc, _ = audited(h)
    accounts = h.client.get("/api/v1/google/ads-accounts").json()
    mcc = next(a["id"] for a in accounts if a["customer_id"] == "1111111111")
    r = h.client.post(
        f"{API}/negative", json={"account_id": mcc, "campaign_id": "11", "text": "kariyer"}
    )
    assert err(r) == "manager_account"
    assert acc != mcc


def test_list_reports_mode_and_events(h: Harness) -> None:
    acc, ch = propose_job_negative(h)
    body = h.client.get(API, params={"account_id": acc}).json()
    assert body["assistant_mode"] is False
    assert body["items"][0]["id"] == ch["id"]
    assert body["items"][0]["events"][0]["event"] == "created"


def test_ai_code_cannot_reach_write_access() -> None:
    """AI modules may not import the change service or the mutation layer (rule 8)."""
    root = Path(__file__).resolve().parents[1] / "src" / "webyuz_backend"
    forbidden = {
        "webyuz_backend.services.changes",
        "webyuz_backend.services.autopilot",
        "webyuz_backend.integrations.google_ads.mutations",
    }
    files = [*(root / "ai").glob("*.py"), root / "services" / "ai.py", root / "api/routes/ai.py"]
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module not in forbidden, path
            if isinstance(node, ast.Import):
                assert not {a.name for a in node.names} & forbidden, path
