import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { accountStatusKey, MetaAdsPage, rangeEnding } from "./MetaAds";

const account = {
  id: "act_100",
  account_id: "100",
  name: "Mağaza TR",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  account_status: 1,
  disable_reason: 0,
  business_name: "WebYüz BM",
  client_id: null,
  visible: true,
  last_seen_at: "2026-12-11T20:00:00Z",
  last_synced_at: "2026-12-11T20:05:00Z",
  last_sync_status: "ok",
  last_sync_error: null,
  synced_from: "2026-11-12",
  synced_to: "2026-12-11",
};
const totals = { impressions: 9000, clicks: 360, spend_micros: 1_530_000_000, ctr: 0.04, cpc_micros: 4_250_000, cpm_micros: 170_000_000 };
const report = {
  account,
  date_from: "2026-11-12",
  date_to: "2026-12-11",
  coverage_complete: true,
  totals,
  days: [{ date: "2026-12-11", ...totals }],
  campaigns: [
    { campaign_id: "11", name: "Kış İndirimi", status: "ACTIVE", effective_status: "ACTIVE", objective: "OUTCOME_SALES", daily_budget_micros: 150_000_000, lifetime_budget_micros: null, ...totals },
  ],
  signals: [
    { code: "MA-001", severity: "medium", campaign_id: null, values: { status: 9 } },
    { code: "MA-005", severity: "medium", campaign_id: "11", values: { last_delivery: "2026-12-08" } },
  ],
};

function setup(status: Record<string, unknown>, accounts: unknown[] = [account]) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((u: string) => {
      calls.push(u);
      if (u.endsWith("/meta/status")) return Promise.resolve(Response.json(status));
      if (u.endsWith("/meta/accounts")) return Promise.resolve(Response.json(accounts));
      if (u.includes("/meta/accounts/act_100/report")) return Promise.resolve(Response.json(report));
      if (u.includes("/clients")) return Promise.resolve(Response.json({ items: [], total: 0 }));
      return Promise.resolve(new Response(null, { status: 404 }));
    }),
  );
  const view = render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <MetaAdsPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return { ...view, calls };
}

const connected = { token_configured: true, secure_store_available: true, api_version: "v27.0", accounts: 1, visible_accounts: 1 };

describe("meta ads page", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("asks for the token in Settings and shows no numbers without it", async () => {
    const { container, calls } = setup({ ...connected, token_configured: false, accounts: 0, visible_accounts: 0 });
    expect(await screen.findByText("Meta bağlantısı kurulmadı")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ayarlara git" })).toHaveAttribute("href", "/settings?tab=meta");
    expect(container.textContent).not.toMatch(/\d+ ?₺|Harcama/);
    expect(calls.some((u) => u.endsWith("/meta/accounts"))).toBe(false);
  });

  it("shows accounts, KPIs in the account currency and campaigns", async () => {
    setup(connected);
    expect(await screen.findByText("Kış İndirimi")).toBeInTheDocument();
    expect(screen.getByText("Etkin")).toBeInTheDocument();
    expect(screen.getByText(/WebYüz BM/)).toBeInTheDocument();
    expect(screen.getAllByText(/1\.530,00/).length).toBeGreaterThan(0);
    expect(screen.getByText(/150,00.*\/ gün/)).toBeInTheDocument();
    expect(screen.getByText(/salt okuma \(Marketing API v27\.0\)/)).toBeInTheDocument();
    expect(screen.getByText("Reklam hesabı etkin değil")).toBeInTheDocument();
    expect(screen.getByText(/Meta hesap durumu: Ek süre içinde/)).toBeInTheDocument();
    expect(screen.getByText(/Kış İndirimi etkin görünüyor ama son 3 gündür gösterim almıyor; son gösterim 2026-12-08/)).toBeInTheDocument();
  });

  it("asks for a sync when the account has no data", async () => {
    setup(connected, [{ ...account, synced_from: null, synced_to: null, last_synced_at: null, last_sync_status: null }]);
    expect(await screen.findByText("Bu hesap için veri yok")).toBeInTheDocument();
    expect(screen.getByText("Hiç senkronize edilmedi")).toBeInTheDocument();
  });
});

describe("helpers", () => {
  it("builds inclusive ranges and maps status codes", () => {
    expect(rangeEnding("2026-12-11", 7)).toEqual({ from: "2026-12-05", to: "2026-12-11" });
    expect(rangeEnding("2026-03-01", 2)).toEqual({ from: "2026-02-28", to: "2026-03-01" });
    expect(accountStatusKey(1)).toBe("active");
    expect(accountStatusKey(101)).toBe("closed");
    expect(accountStatusKey(42)).toBe("unknown");
    expect(accountStatusKey(null)).toBe("unknown");
  });
});
