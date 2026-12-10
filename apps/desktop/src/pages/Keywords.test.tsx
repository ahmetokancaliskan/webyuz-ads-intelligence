import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { filterKeywords, KeywordsPage } from "./Keywords";
import { SearchTermsPage } from "./SearchTerms";

type Init = { method?: string; body?: string } | undefined;

const account = {
  id: "a1",
  customer_id: "2222222222",
  descriptive_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  is_manager: false,
  is_test_account: false,
  status: "ENABLED",
  last_synced_at: null,
  access: [{ connection_id: "c1", connection_email: "a@example.com", login_customer_id: null, hidden: false, last_verified_at: null }],
};
const zero = { impressions: 0, clicks: 0, cost_micros: 0, conversions: 0, conversions_value_micros: 0, all_conversions: 0, ctr: null, average_cpc_micros: null, conversion_rate: null, cost_per_conversion_micros: null, roas: null };
const m = (cost: number, conv: number) => ({ ...zero, impressions: 100, clicks: 10, cost_micros: cost, conversions: conv, ctr: 0.1, average_cpc_micros: cost / 10 });
const coverage = (complete: boolean) => ({
  account_id: "a1",
  customer_id: "2222222222",
  account_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  date_from: "2026-11-11",
  date_to: "2026-12-10",
  synced_from: complete ? "2026-11-11" : null,
  synced_to: complete ? "2026-12-10" : null,
  coverage_complete: complete,
  last_synced_at: null,
});
const kw = (id: string, text: string | null, status: string | null, cost: number, conv: number) => ({
  ad_group_id: "g1",
  criterion_id: id,
  text,
  match_type: "PHRASE",
  status,
  quality_score: 7,
  campaign_name: "Arama",
  ad_group_name: "İmplant",
  metrics: m(cost, conv),
});
const keywords = [kw("1", "diş implantı", "ENABLED", 200_000_000, 3), kw("2", "IŞIKLI DİŞ BEYAZLATMA", "PAUSED", 90_000_000, 0), kw("3", null, null, 10_000_000, 0)];

function setup(page: React.ReactNode, handler: (u: string, i: Init) => Response | undefined) {
  const fetchMock = vi.fn((u: string, i: Init) => {
    const r = handler(u, i);
    if (r) return Promise.resolve(r);
    if (u.endsWith("/google/ads-accounts")) return Promise.resolve(Response.json([account]));
    if (u.includes("/sync/usage")) return Promise.resolve(Response.json({ operations_used_24h: 6, daily_budget: 2000 }));
    if (u.includes("/sync/jobs")) return Promise.resolve(Response.json([]));
    return Promise.resolve(new Response(null, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <MemoryRouter>{page}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("keyword filter", () => {
  it("matches Turkish text regardless of case and letters, and finds spend without conversions", () => {
    expect(filterKeywords(keywords, { q: "isikli dis", status: "", wasteOnly: false }).map((k) => k.criterion_id)).toEqual(["2"]);
    expect(filterKeywords(keywords, { q: "implant", status: "", wasteOnly: false }).map((k) => k.criterion_id)).toEqual(["1", "2", "3"]); // ad group "İmplant"
    expect(filterKeywords(keywords, { q: "", status: "PAUSED", wasteOnly: false }).map((k) => k.criterion_id)).toEqual(["2"]);
    expect(filterKeywords(keywords, { q: "", status: "", wasteOnly: true }).map((k) => k.criterion_id)).toEqual(["2", "3"]);
  });
});

describe("keyword and search term pages", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("lists keywords with match type, quality score and a filter", async () => {
    setup(<KeywordsPage />, (u) => (u.includes("/reports/keywords") ? Response.json({ ...coverage(true), keywords }) : undefined));
    expect(await screen.findByText("diş implantı")).toBeInTheDocument();
    expect(screen.getByText("Kaldırılmış anahtar kelime (3)")).toBeInTheDocument();
    expect(screen.getAllByText("Sıralı").length).toBe(3);
    expect(screen.getAllByText(/200,00/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByLabelText("Yalnızca harcayıp dönüşüm getirmeyenler"));
    await waitFor(() => expect(screen.queryByText("diş implantı")).not.toBeInTheDocument());
    expect(screen.getByText("2 / 3")).toBeInTheDocument();
  });

  it("warns instead of showing an empty table as zeros when nothing is synced", async () => {
    setup(<KeywordsPage />, (u) => (u.includes("/reports/keywords") ? Response.json({ ...coverage(false), keywords: [] }) : undefined));
    expect(await screen.findByRole("status")).toHaveTextContent("henüz veri senkronize edilmedi");
    expect(screen.getByText("Anahtar kelime yok")).toBeInTheDocument();
  });

  it("searches terms on the backend and says when the list is cut", async () => {
    const fetchMock = setup(<SearchTermsPage />, (u) =>
      u.includes("/reports/search-terms")
        ? Response.json({
            ...coverage(true),
            total: 812,
            search_terms: [
              { search_term: "ankara diş implant fiyatları", campaign_id: "11", ad_group_id: "g1", campaign_name: "Arama", ad_group_name: "İmplant", status: "NONE", metrics: m(55_000_000, 0) },
            ],
          })
        : undefined,
    );
    expect(await screen.findByText("ankara diş implant fiyatları")).toBeInTheDocument();
    expect(screen.getByText("Eklenmedi")).toBeInTheDocument();
    expect(screen.getByText(/En yüksek maliyetli 1 terim gösteriliyor \(812 sonuç\)/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ara"), { target: { value: "fiyat" } });
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => u.includes("/reports/search-terms") && u.includes("q=fiyat"))).toBe(true));
  });
});
