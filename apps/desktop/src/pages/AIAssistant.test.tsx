import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { __setBackendForTests } from "@/lib/backend";
import type { AIAnalysis, AIStatus } from "@/lib/schemas";

import { aiBlocker, AnalysisView, ChatPanel, chatWorstCaseMicros, expandAliases } from "./AIAssistant";
import { SectorHint } from "./ClientForm";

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

describe("account chat", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("sends the whole conversation and shows the answer with real campaign names", async () => {
    __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) });
    const bodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((u: string, init?: RequestInit) => {
        if (u.includes("/ai/chat")) {
          bodies.push(JSON.parse(String(init?.body)));
          return Promise.resolve(
            Response.json({
              status: "succeeded",
              error_code: null,
              answer: "K1 en çok harcıyor.",
              finding_refs: ["F1"],
              dropped_refs: 0,
              findings: { F1: { fingerprint: "ST-001|search_term|x", rule_id: "ST-001", entity_label: "x", severity: "high" } },
              campaigns: { K1: "Implant Arama" },
              input_tokens: 9000,
              cache_read_tokens: 8000,
              output_tokens: 200,
              cost_usd_micros: 8000,
            }),
          );
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );
    render(
      <QueryClientProvider client={createQueryClient()}>
        <ChatPanel accountId="a1" usd={usd} contextTokens={8000} />
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByLabelText("Hesap hakkında sor"), { target: { value: "Nereye para gidiyor?" } });
    fireEvent.click(screen.getByRole("button", { name: /Gönder/ }));
    expect(await screen.findByText("Implant Arama en çok harcıyor.")).toBeInTheDocument();
    expect(screen.getByText(/F1 · İş ilanı/)).toBeInTheDocument();
    expect(bodies[0]).toEqual({ account_id: "a1", messages: [{ role: "user", content: "Nereye para gidiyor?" }] });
    expect(screen.getAllByTestId(/chat-/)).toHaveLength(2);
  });

  it("states an honest upper bound for one answer", () => {
    expect(chatWorstCaseMicros(8000)).toBe(50_000 + 100_000);
  });
});

describe("sector hint", () => {
  afterEach(cleanup);
  it("explains what the sector changes and that negatives are only ideas", () => {
    render(
      <SectorHint
        profile={{ primary_kpi: "bookings", local_service: true, phone_first: true, free_allowed: [], info_allowed: [], irrelevant: [], negative_ideas: ["fakültesi", "staj"] }}
      />,
    );
    expect(screen.getByTestId("sector-hint")).toHaveTextContent("Ana dönüşüm: randevu/rezervasyon · yerel hizmet · telefon öncelikli");
    expect(screen.getByTestId("sector-hint")).toHaveTextContent("otomatik eklenmez");
  });
});
