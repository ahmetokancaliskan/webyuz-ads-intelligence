import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { CampaignsPage, delta, isoDaysAgo } from "./Campaigns";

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
const totals = { ...zero, impressions: 1500, clicks: 75, cost_micros: 375_500_000, conversions: 5, ctr: 0.05, average_cpc_micros: 5_006_667, cost_per_conversion_micros: 75_100_000, roas: 13.3 };
const report = (coverage: boolean) => ({
  account_id: "a1",
  customer_id: "2222222222",
  account_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  date_from: "2026-11-11",
  date_to: "2026-12-10",
  previous_from: "2026-10-12",
  previous_to: "2026-11-10",
  synced_from: coverage ? "2026-11-11" : null,
  synced_to: coverage ? "2026-12-10" : null,
  coverage_complete: coverage,
  last_synced_at: null,
  totals: coverage ? totals : zero,
  previous_totals: coverage ? { ...totals, clicks: 50 } : zero,
  campaigns: coverage
    ? [{ campaign_id: "11", name: "Diş Implant Arama", status: "ENABLED", primary_status: "ELIGIBLE", channel_type: "SEARCH", bidding_strategy_type: "MAXIMIZE_CONVERSIONS", budget_amount_micros: 500_000_000, metrics: totals }]
    : [],
});

function setup(handler: (u: string, i: Init) => Response | undefined) {
  const fetchMock = vi.fn((u: string, i: Init) => {
    const r = handler(u, i);
    if (r) return Promise.resolve(r);
    if (u.endsWith("/google/ads-accounts")) return Promise.resolve(Response.json([account]));
    if (u.includes("/sync/usage")) return Promise.resolve(Response.json({ operations_used_24h: 4, daily_budget: 2000 }));
    if (u.includes("/sync/jobs")) return Promise.resolve(Response.json([]));
    return Promise.resolve(new Response(null, { status: 404 }));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <CampaignsPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("campaigns helpers", () => {
  it("computes local dates and deltas without dividing by zero", () => {
    expect(isoDaysAgo(0, new Date(2026, 11, 10, 23, 30))).toBe("2026-12-10");
    expect(isoDaysAgo(10, new Date(2026, 2, 5))).toBe("2026-02-23");
    expect(delta(75, 50)).toBeCloseTo(0.5);
    expect(delta(5, 0)).toBeNull();
    expect(delta(null, 3)).toBeNull();
  });
});

describe("campaigns page", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("shows synced figures in the account currency with the previous-period change", async () => {
    setup((u) => (u.includes("/reports/campaigns") ? Response.json(report(true)) : undefined));
    expect(await screen.findByText("Diş Implant Arama")).toBeInTheDocument();
    expect(screen.getAllByText(/375,50/).length).toBeGreaterThan(0);
    expect(screen.getByText("+50 %")).toBeInTheDocument(); // clicks 50 -> 75
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("warns instead of showing zeros when nothing is synced, and can start a sync", async () => {
    const fetchMock = setup((u, i) => {
      if (u.includes("/reports/campaigns")) return Response.json(report(false));
      if (u.endsWith("/sync") && i?.method === "POST")
        return Response.json({ queued: 1, job_ids: ["j1"], skipped_open: 0, skipped_no_access: 0 }, { status: 202 });
      return undefined;
    });
    expect(await screen.findByRole("status")).toHaveTextContent("henüz veri senkronize edilmedi");
    fireEvent.click(screen.getByRole("button", { name: /^Senkronize et/ }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u, i]) => u.endsWith("/sync") && i?.method === "POST");
      expect(call?.[1]?.body).toBe(JSON.stringify({ account_ids: ["a1"] }));
    });
  });
});
