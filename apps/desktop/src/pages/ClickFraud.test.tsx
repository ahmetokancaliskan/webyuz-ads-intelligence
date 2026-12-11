import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { ClickFraudPage, rateDeltaPoints } from "./ClickFraud";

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
const base = {
  account_id: "a1",
  customer_id: "2222222222",
  account_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  date_from: "2026-11-11",
  date_to: "2026-12-10",
  previous_from: "2026-10-12",
  previous_to: "2026-11-10",
  synced_from: "2026-11-11",
  synced_to: "2026-12-10",
  coverage_complete: true,
  last_synced_at: null,
  stream_status: "ok",
  stream_error: null,
  totals: { clicks: 900, invalid_clicks: 100, rate: 0.1 },
  previous_totals: { clicks: 980, invalid_clicks: 20, rate: 0.02 },
  days: [
    { date: "2026-12-09", clicks: 0, invalid_clicks: 0, rate: null },
    { date: "2026-12-10", clicks: 900, invalid_clicks: 100, rate: 0.1 },
  ],
  campaigns: [
    { campaign_id: "13", name: "PMax Kampanyası", status: "ENABLED", channel_type: "PERFORMANCE_MAX", ip_exclusion: "account", clicks: 300, invalid_clicks: 80, rate: 80 / 380 },
    { campaign_id: "11", name: "Arama", status: "ENABLED", channel_type: "SEARCH", ip_exclusion: "campaign", clicks: 600, invalid_clicks: 20, rate: 20 / 620 },
  ],
  signals: [
    { code: "CQ-001", severity: "medium", campaign_id: null, date: null, values: { rate: 0.1, invalid: 100, total: 1000 } },
    { code: "CQ-004", severity: "info", campaign_id: "13", date: null, values: { rate: 0.21, search_partners: false, display_network: true } },
  ],
};

function setup(body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn((u: string) => {
      if (u.includes("/reports/click-quality")) return Promise.resolve(Response.json(body));
      if (u.endsWith("/google/ads-accounts")) return Promise.resolve(Response.json([account]));
      if (u.includes("/sync/usage")) return Promise.resolve(Response.json({ operations_used_24h: 6, daily_budget: 2000 }));
      if (u.includes("/sync/jobs")) return Promise.resolve(Response.json([]));
      return Promise.resolve(new Response(null, { status: 404 }));
    }),
  );
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <ClickFraudPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("click quality page", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("explains signals with their numbers and the IP exclusion level", async () => {
    const { container } = setup(base);
    expect(await screen.findByText("Hesapta geçersiz tıklama oranı yüksek")).toBeInTheDocument();
    expect(screen.getByText(/1\.000 tıklamanın 100 tanesi \(10 %\) geçersiz sayıldı/)).toBeInTheDocument();
    expect(screen.getByText(/PMax Kampanyası için şu ağlar açık: Görüntülü Reklam Ağı/)).toBeInTheDocument();
    expect(screen.getByText("Yalnızca hesap düzeyi")).toBeInTheDocument();
    expect(screen.getByText("Kampanya veya hesap düzeyi")).toBeInTheDocument();
    expect(screen.getByText(/\+8 puan/)).toBeInTheDocument();
    expect(container.textContent).toContain("IP adresini vermez");
    expect(container.textContent).not.toContain("₺");
    // Days without clicks are not listed as zeros.
    expect(screen.queryByText("2026-12-09")).not.toBeInTheDocument();
  });

  it("says when Google returned no invalid click data", async () => {
    setup({ ...base, stream_status: "unavailable", stream_error: "query_error:PROHIBITED_METRIC_IN_SELECT_OR_WHERE_CLAUSE", coverage_complete: false, synced_from: null, synced_to: null, totals: { clicks: 0, invalid_clicks: 0, rate: null }, days: [], campaigns: [], signals: [] });
    expect(await screen.findByText(/geçersiz tıklama verisini döndürmedi/)).toBeInTheDocument();
    expect(screen.getByText("Geçersiz tıklama verisi yok")).toBeInTheDocument();
  });
});

describe("rate delta", () => {
  it("is in percentage points and null without data", () => {
    expect(rateDeltaPoints(0.1, 0.02)).toBeCloseTo(8);
    expect(rateDeltaPoints(null, 0.02)).toBeNull();
  });
});
