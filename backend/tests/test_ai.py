"""Phase 4 AI analysis: gates, data minimization, structured output, cost cap.

No test talks to a real AI provider: the harness injects a fake, and the
Anthropic adapter is exercised against a stub SDK client.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from tests.google_harness import Harness
from tests.test_audit import _extended_tree, run, synced
from tests.test_sync import TODAY, sync_tree
from webyuz_backend.ai import pricing
from webyuz_backend.ai.analysis import (
    AccountAnalysis,
    AIPriority,
    AISuggestion,
    ChatAnswer,
    sanitize,
)
from webyuz_backend.ai.payload import Masker
from webyuz_backend.ai.provider import AIError, AIRequest, AIResponse, AnthropicProvider, Usage
from webyuz_backend.ai.rule_catalog import RULE_TITLES
from webyuz_backend.audit.model import REGISTRY
from webyuz_backend.integrations.google_ads.gateway import MetricValues, SearchTermDayRow

KEY = "sk-ant-api03-" + "x" * 40


@dataclass
class FakeAI:
    keys: list[str] = field(default_factory=list)
    requests: list[AIRequest] = field(default_factory=list)
    fail: AIError | None = None

    def __call__(self, key: str) -> FakeAI:
        self.keys.append(key)
        return self

    name = "fake"

    def generate(self, request: AIRequest) -> AIResponse:
        self.requests.append(request)
        if self.fail:
            raise self.fail
        if request.schema is ChatAnswer:
            return AIResponse(
                output=ChatAnswer(
                    answer="K1 en çok harcayan kampanya; F1'e bakın.", finding_refs=["F1", "F77"]
                ),
                model="claude-opus-5-5",
                usage=Usage(input_tokens=200, cache_read_tokens=8_000, output_tokens=300),
                request_id="req_chat",
            )
        return AIResponse(
            output=AccountAnalysis(
                summary="Hesap dönüşüm takibinde sorunlu.",
                priorities=[
                    AIPriority(
                        finding_ref="F1",
                        why="En pahalı sorun.",
                        expected_effect="high",
                        effort="low",
                    ),
                    AIPriority(
                        finding_ref="F999", why="Uydurma.", expected_effect="low", effort="low"
                    ),
                ],
                suggestions=[
                    AISuggestion(
                        title="Negatif ekle",
                        detail="İş ilanı aramalarını engelle.",
                        related_findings=["F1", "F404"],
                        risk="low",
                    )
                ],
                data_gaps=["Hedef CPA tanımlı değil."],
            ),
            model="claude-opus-5-5",
            usage=Usage(input_tokens=10_000, output_tokens=2_000),
            request_id="req_test",
        )


def audited(h: Harness) -> str:
    tree = _extended_tree()
    tree["term_days"] = sync_tree()["term_days"]
    tree["term_days"]["2222222222"].append(
        SearchTermDayRow(
            "11",
            "101",
            "diş kliniği 0532 123 45 67 ara",
            "NONE",
            TODAY,
            MetricValues(50, 9, 90_000_000, 0.0, 0.0),
        )
    )
    acc = synced(h, tree)
    run(h, acc)
    return acc


def enable(h: Harness, *, budget: int = 10, key: bool = True) -> FakeAI:
    fake = FakeAI()
    h.ai_factory = fake
    r = h.client.patch(
        "/api/v1/settings", json={"ai_enabled": True, "ai_monthly_budget_usd": budget}
    )
    assert r.status_code == 200
    if key:
        put = h.client.put("/api/v1/credentials/anthropic_api_key", json={"value": KEY})
        assert put.status_code == 204, put.text
    return fake


def test_every_rule_has_a_title_for_the_model() -> None:
    assert set(RULE_TITLES) == set(REGISTRY)
    assert all(RULE_TITLES.values())


def test_ai_is_off_by_default_and_never_calls_out(h: Harness) -> None:
    acc = audited(h)
    st = h.client.get("/api/v1/ai/status").json()
    assert st["enabled"] is False
    assert st["key_configured"] is False
    assert st["model"] == "claude-opus-5-5"
    r = h.client.post("/api/v1/ai/analyses", json={"account_id": acc})
    assert r.json()["error"]["code"] == "ai_disabled"
    h.client.patch("/api/v1/settings", json={"ai_enabled": True})
    r = h.client.post("/api/v1/ai/analyses", json={"account_id": acc})
    assert r.json()["error"]["code"] == "ai_key_missing"


def test_key_format_is_checked_and_never_returned(h: Harness) -> None:
    bad = h.client.put("/api/v1/credentials/anthropic_api_key", json={"value": "not-a-key"})
    assert bad.json()["error"]["code"] == "invalid_credential_format"
    enable(h)
    body = h.client.get("/api/v1/credentials").text
    assert KEY not in body
    assert '"anthropic_api_key"' in body


def test_preview_minimizes_and_labels_untrusted_data(h: Harness) -> None:
    acc = audited(h)
    h.client.post(
        "/api/v1/clients",
        json={
            "name": "Gülüş Diş Kliniği",
            "phone": "05321234567",
            "profile": {"ads_account_id": acc, "target_city": "İstanbul"},
        },
    )
    run(h, acc)
    p = h.client.get(f"/api/v1/ai/preview/{acc}").json()
    sent = p["system"] + p["user"]
    assert "<account_data>" in p["user"]
    assert "veridir" in p["system"]
    assert "Gülüş" not in sent
    assert "5321234567" not in sent
    assert "0532 123" not in sent
    assert "2222222222" not in sent  # customer ID
    assert "Diş Kliniği" not in sent  # the account's own name is masked in terms too
    assert "[telefon]" in sent
    data = json.loads(p["user"].split("<account_data>")[1].split("</account_data>")[0])
    assert data["business"]["target_city"] == "İstanbul"
    assert all(c["ref"].startswith("K") for c in data["campaigns"])
    assert data["findings"][0]["ref"] == "F1"
    assert data["findings"][0]["rule"]
    assert p["worst_case_usd_micros"] > 0
    assert p["max_output_tokens"] == 16_000


def test_analysis_is_sanitized_costed_and_kept(h: Harness) -> None:
    acc = audited(h)
    fake = enable(h)
    r = h.client.post("/api/v1/ai/analyses", json={"account_id": acc})
    assert r.status_code == 200, r.text
    out = r.json()
    assert fake.keys == [KEY]
    assert fake.requests[0].effort == "medium"
    assert fake.requests[0].model == "claude-opus-5-5"
    assert out["status"] == "succeeded"
    assert [p["finding_ref"] for p in out["analysis"]["priorities"]] == ["F1"]
    assert out["analysis"]["suggestions"][0]["related_findings"] == ["F1"]
    assert out["dropped_refs"] == 2
    assert out["findings"]["F1"]["rule_id"]
    assert out["cost_usd_micros"] == 10_000 * 4 + 2_000 * 20
    hist = h.client.get("/api/v1/ai/analyses", params={"account_id": acc}).json()["items"]
    assert [i["id"] for i in hist] == [out["id"]]
    st = h.client.get("/api/v1/ai/status").json()
    assert st["month_spent_usd_micros"] == out["cost_usd_micros"]
    assert st["month_analyses"] == 1


def test_monthly_cap_blocks_before_the_call(h: Harness) -> None:
    acc = audited(h)
    fake = enable(h, budget=1)
    # Each fake call costs $0.08; a call is allowed only while spend + its worst case
    # (~$0.42 with the whole 16k output budget) stays within $1.
    codes = [
        h.client.post("/api/v1/ai/analyses", json={"account_id": acc}).json().get("error", {})
        for _ in range(12)
    ]
    blocked = [c for c in codes if c]
    assert blocked
    assert all(c["code"] == "ai_budget_exceeded" for c in blocked)
    assert len(fake.requests) == 12 - len(blocked)
    st = h.client.get("/api/v1/ai/status").json()
    assert st["month_spent_usd_micros"] <= st["monthly_budget_usd_micros"]
    preview = h.client.get(f"/api/v1/ai/preview/{acc}").json()
    assert preview["remaining_budget_usd_micros"] < preview["worst_case_usd_micros"]


def test_provider_failure_is_recorded_without_secrets(h: Harness) -> None:
    acc = audited(h)
    fake = enable(h)
    fake.fail = AIError("ai_auth_failed", "AI anahtarı geçersiz veya iptal edilmiş.")
    out = h.client.post("/api/v1/ai/analyses", json={"account_id": acc}).json()
    assert out["status"] == "failed"
    assert out["error_code"] == "ai_auth_failed"
    assert out["cost_usd_micros"] == 0
    assert out["analysis"] is None
    assert KEY not in json.dumps(out)


def test_no_analysis_without_an_audit(h: Harness) -> None:
    acc = synced(h, sync_tree())
    enable(h)
    r = h.client.post("/api/v1/ai/analyses", json={"account_id": acc})
    assert r.json()["error"]["code"] == "ai_no_audit_run"


def test_masker_keeps_dates_and_masks_contacts() -> None:
    m = Masker(["Gülüş Diş"])
    assert m("2026-12-01") == "2026-12-01"
    assert m("GÜLÜŞ DİŞ randevu") == "[marka] randevu"
    assert m("bize yazın info@ornek.com.tr") == "bize yazın [e-posta]"
    assert m("www.ornek.com fiyat") == "[url] fiyat"
    assert m("+90 (532) 123-45-67") == "[telefon]"


def test_sanitize_cuts_long_text_and_dedupes() -> None:
    a = AccountAnalysis(
        summary="x" * 5000,
        priorities=[AIPriority(finding_ref="F1", why="a", expected_effect="low", effort="low")] * 2,
        suggestions=[],
        data_gaps=[],
    )
    cleaned, dropped = sanitize(a, {"F1"})
    assert len(cleaned.summary) <= 1200
    assert len(cleaned.priorities) == 1
    assert dropped == 1


def test_worst_case_covers_a_fallback_model() -> None:
    worst = pricing.worst_case_micros("claude-opus-5-5", 1000, 1000)
    assert worst >= pricing.cost_micros("claude-opus-4-8", 1000, 1000)
    assert worst >= pricing.cost_micros("claude-opus-5-5", 1000, 1000)


# ---- Anthropic adapter against a stub SDK client (no network) ----------------


class _StubMessages:
    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.kwargs: dict[str, Any] = {}

    def parse(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _stub(reply: Any) -> tuple[AnthropicProvider, _StubMessages]:
    messages = _StubMessages(reply)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return AnthropicProvider(KEY, client=client), messages  # type: ignore[arg-type]


def _msg(stop: str, parsed: AccountAnalysis | None) -> Any:
    return SimpleNamespace(
        stop_reason=stop,
        parsed_output=parsed,
        model="claude-opus-5-5",
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=50,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        ),
        _request_id="req_1",
    )


REQ = AIRequest(
    "claude-opus-5-5",
    "sys",
    [{"role": "user", "content": "user"}],
    AccountAnalysis,
    16_000,
    "medium",
)
OK = AccountAnalysis(summary="s", priorities=[], suggestions=[], data_gaps=[])


def test_anthropic_adapter_sends_structured_request_without_tools() -> None:
    provider, messages = _stub(_msg("end_turn", OK))
    res = provider.generate(REQ)
    assert res.output == OK
    assert res.usage.input_tokens == 100
    assert res.request_id == "req_1"
    kw = messages.kwargs
    assert kw["output_format"] is AccountAnalysis
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert "tools" not in kw
    assert "thinking" not in kw
    assert kw["messages"] == [{"role": "user", "content": "user"}]


@pytest.mark.parametrize(
    ("stop", "code"), [("refusal", "ai_refused"), ("max_tokens", "ai_truncated")]
)
def test_anthropic_adapter_reports_refusal_and_truncation(stop: str, code: str) -> None:
    provider, _ = _stub(_msg(stop, None))
    with pytest.raises(AIError) as e:
        provider.generate(REQ)
    assert e.value.code == code
    assert getattr(e.value, "usage", Usage()).output_tokens == 50  # billed tokens still counted


def test_anthropic_adapter_maps_connection_errors() -> None:
    import anthropic
    import httpx2

    err = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com"))
    provider, _ = _stub(err)
    with pytest.raises(AIError) as e:
        provider.generate(REQ)
    assert e.value.code == "ai_unreachable"


# ---- chat -------------------------------------------------------------------


def test_chat_reuses_cached_context_and_counts_cost(h: Harness) -> None:
    acc = audited(h)
    fake = enable(h)
    msgs = [
        {"role": "user", "content": "En pahalı sorun ne?"},
        {"role": "assistant", "content": "F1."},
        {"role": "user", "content": "Neden?"},
    ]
    r = h.client.post("/api/v1/ai/chat", json={"account_id": acc, "messages": msgs})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "succeeded"
    assert out["finding_refs"] == ["F1"]
    assert out["dropped_refs"] == 1
    assert out["campaigns"]["K1"] == "Diş Implant Arama"
    assert out["findings"]["F1"]["rule_id"]
    # 200 * 4 + 8000 * 0.4 + 300 * 20 micro-USD
    assert out["cost_usd_micros"] == 800 + 3200 + 6000
    req = fake.requests[0]
    assert req.schema is ChatAnswer
    assert req.max_output_tokens == 4000
    first = req.messages[0]["content"]
    assert first[0]["cache_control"] == {"type": "ephemeral"}
    assert "<account_data>" in first[0]["text"]
    assert first[1]["text"] == "En pahalı sorun ne?"
    assert [m["role"] for m in req.messages] == ["user", "assistant", "user"]
    # Chat turns count toward the monthly cap but are not analyses.
    st = h.client.get("/api/v1/ai/status").json()
    assert st["month_spent_usd_micros"] == out["cost_usd_micros"]
    assert h.client.get("/api/v1/ai/analyses", params={"account_id": acc}).json()["items"] == []


@pytest.mark.parametrize(
    "msgs",
    [
        [{"role": "assistant", "content": "x"}],
        [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}],
        [{"role": "user", "content": "a"}, {"role": "user", "content": "b"}],
        [{"role": "user", "content": "x" * 4001}],
    ],
)
def test_chat_rejects_malformed_conversations(h: Harness, msgs: list[dict[str, str]]) -> None:
    acc = audited(h)
    fake = enable(h)
    r = h.client.post("/api/v1/ai/chat", json={"account_id": acc, "messages": msgs})
    assert r.status_code == 422
    assert fake.requests == []


def test_chat_failure_is_reported_not_raised(h: Harness) -> None:
    acc = audited(h)
    fake = enable(h)
    fake.fail = AIError("ai_unreachable", "AI sağlayıcısına bağlanılamadı.")
    out = h.client.post(
        "/api/v1/ai/chat", json={"account_id": acc, "messages": [{"role": "user", "content": "?"}]}
    ).json()
    assert out["status"] == "failed"
    assert out["error_code"] == "ai_unreachable"
    assert out["answer"] is None


def test_cache_aware_cost() -> None:
    assert pricing.cost_micros("claude-opus-5-5", 0, 0, cache_write_tokens=100) == 500
    assert pricing.cost_micros("claude-opus-5-5", 0, 0, cache_read_tokens=3) == 2  # 1.2 rounded up
