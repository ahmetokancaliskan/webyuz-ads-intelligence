import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import type { AIAnalysis, AIStatus } from "@/lib/schemas";

import { aiBlocker, AnalysisView, expandAliases } from "./AIAssistant";

const status = (over: Partial<AIStatus> = {}): AIStatus => ({
  provider: "anthropic",
  model: "claude-opus-5-5",
  enabled: true,
  key_configured: true,
  secure_store_available: true,
  monthly_budget_usd_micros: 10_000_000,
  month_spent_usd_micros: 0,
  month_analyses: 0,
  ...over,
});

const analysis = (over: Partial<AIAnalysis> = {}): AIAnalysis => ({
  id: "x1",
  account_id: "a1",
  audit_run_id: "r1",
  created_at: "2026-12-10T21:00:00Z",
  provider: "anthropic",
  model: "claude-opus-5-5",
  status: "succeeded",
  error_code: null,
  input_tokens: 10_000,
  output_tokens: 2_000,
  cost_usd_micros: 80_000,
  analysis: {
    summary: "K1 bütçesinin üçte biri iş ilanı aramalarına gidiyor.",
    priorities: [{ finding_ref: "F1", why: "K1 için en pahalı sorun.", expected_effect: "high", effort: "low" }],
    suggestions: [{ title: "Negatif ekle", detail: "İş ilanı terimlerini K1'de engelle.", related_findings: ["F1"], risk: "low" }],
    data_gaps: ["Hedef CPA tanımlı değil."],
  },
  dropped_refs: 1,
  findings: { F1: { fingerprint: "ST-001|search_term|x", rule_id: "ST-001", entity_label: "diş hekimi iş ilanı", severity: "high" } },
  campaigns: { K1: "Diş Implant Arama" },
  ...over,
});

const usd = (v: number) => `$${(v / 1_000_000).toFixed(2)}`;

describe("AI analysis page parts", () => {
  afterEach(cleanup);

  it("maps campaign aliases back to names locally", () => {
    expect(expandAliases("K1 ve K12, KK1 değil", { K1: "Arama", K12: "Marka" })).toBe("Arama ve Marka, KK1 değil");
  });

  it("names the first thing that blocks an analysis", () => {
    expect(aiBlocker(status())).toBeNull();
    expect(aiBlocker(status({ enabled: false, key_configured: false }))).toBe("disabled");
    expect(aiBlocker(status({ key_configured: false }))).toBe("key");
    expect(aiBlocker(status({ secure_store_available: false }))).toBe("store");
  });

  it("shows the interpretation with real campaign names, rule titles and cost", () => {
    render(
      <MemoryRouter>
        <AnalysisView a={analysis()} usd={usd} locale="tr-TR" />
      </MemoryRouter>,
    );
    expect(screen.getByText(/Diş Implant Arama bütçesinin/)).toBeInTheDocument();
    expect(screen.getAllByText(/F1 · İş ilanı/).length).toBeGreaterThan(0);
    expect(screen.getByText("Etki: yüksek")).toBeInTheDocument();
    expect(screen.getByText(/\$0\.08/)).toBeInTheDocument();
    expect(screen.getByText(/1 geçersiz bulgu referansı/)).toBeInTheDocument();
  });

  it("shows a failed analysis as an error, not as results", () => {
    render(<AnalysisView a={analysis({ status: "failed", error_code: "ai_auth_failed", analysis: null })} usd={usd} locale="tr-TR" />);
    expect(screen.getByText("AI anahtarı geçersiz veya iptal edilmiş.")).toBeInTheDocument();
    expect(screen.queryByText("Öncelikler")).toBeNull();
  });
});
