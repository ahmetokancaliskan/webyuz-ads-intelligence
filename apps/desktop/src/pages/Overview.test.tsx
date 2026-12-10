import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { __setBackendForTests } from "@/lib/backend";

import { AccountsDashboard } from "./Overview";

const zero = { impressions: 0, clicks: 0, cost_micros: 0, conversions: 0, conversions_value_micros: 0, all_conversions: 0, ctr: null, average_cpc_micros: null, conversion_rate: null, cost_per_conversion_micros: null, roas: null };
const m = (cost: number, clicks: number) => ({ ...zero, impressions: clicks * 10, clicks, cost_micros: cost, ctr: 0.1 });
const acc = (id: string, name: string, cur: string, synced: boolean, complete: boolean, cost: number) => ({
  account_id: id,
  customer_id: id.padStart(10, "1"),
  account_name: name,
  currency_code: cur,
  time_zone: "Europe/Istanbul",
  last_synced_at: synced ? "2026-12-10T10:00:00Z" : null,
  synced_from: synced ? "2026-11-11" : null,
  synced_to: synced ? "2026-12-10" : null,
  coverage_complete: complete,
  totals: m(cost, 50),
  previous_totals: m(cost / 2, 40),
});
const body = (accounts: ReturnType<typeof acc>[], currencies: unknown[]) => ({
  date_from: "2026-11-11",
  date_to: "2026-12-10",
  previous_from: "2026-10-12",
  previous_to: "2026-11-10",
  accounts,
  currencies,
});

function setup(payload: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn((u: string) => Promise.resolve(u.includes("/reports/accounts") ? Response.json(payload) : new Response(null, { status: 404 }))),
  );
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <AccountsDashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("multi-account dashboard", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("shows one summary per currency and never a mixed total", async () => {
    setup(
      body(
        [acc("2", "Diş Kliniği", "TRY", true, true, 375_500_000), acc("3", "Avukatlık Bürosu", "EUR", true, false, 40_000_000), acc("4", "Gizli Hesap", "TRY", false, false, 0)],
        [
          { currency_code: "TRY", accounts: 1, incomplete_accounts: 0, totals: m(375_500_000, 50), previous_totals: m(187_750_000, 40) },
          { currency_code: "EUR", accounts: 1, incomplete_accounts: 1, totals: m(40_000_000, 50), previous_totals: m(20_000_000, 40) },
        ],
      ),
    );
    expect(await screen.findByText("TRY hesapları (1)")).toBeInTheDocument();
    expect(screen.getByText("EUR hesapları (1)")).toBeInTheDocument();
    expect(screen.getByText("Para birimleri ayrı gösterilir; toplanmaz.")).toBeInTheDocument();
    expect(screen.getByText("1 hesabın verisi eksik")).toBeInTheDocument();
    expect(screen.getByText("Kısmi veri")).toBeInTheDocument();
    expect(screen.getByText("Senkronize edilmedi")).toBeInTheDocument();
    expect(screen.getAllByText("+100 %").length).toBeGreaterThan(0);
    expect(screen.queryByText(/415,50/)).not.toBeInTheDocument(); // 375,50 TRY + 40 EUR must never appear
  });

  it("shows dashes, not zeros, before any account is synced", async () => {
    setup(body([acc("4", "Gizli Hesap", "TRY", false, false, 0)], []));
    expect(await screen.findByText("Veri senkronizasyonu henüz yok")).toBeInTheDocument();
    expect(screen.queryByText(/0,00/)).not.toBeInTheDocument();
  });
});
