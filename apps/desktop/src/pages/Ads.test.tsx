import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { AdsPage, filterAds } from "./Ads";
import { ConversionsPage } from "./Conversions";

const account = {
  id: "a1",
  customer_id: "2222222222",
  descriptive_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  is_manager: false,
  is_test_account: false,
  status: "ENABLED",
  last_synced_at: "2026-12-10T10:00:00Z",
  access: [{ connection_id: "c1", connection_email: "a@example.com", login_customer_id: null, hidden: false, last_verified_at: null }],
};
const zero = { impressions: 0, clicks: 0, cost_micros: 0, conversions: 0, conversions_value_micros: 0, all_conversions: 0, ctr: null, average_cpc_micros: null, conversion_rate: null, cost_per_conversion_micros: null, roas: null };
const coverage = {
  account_id: "a1",
  customer_id: "2222222222",
  account_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  date_from: "2026-11-11",
  date_to: "2026-12-10",
  synced_from: "2026-11-11",
  synced_to: "2026-12-10",
  coverage_complete: true,
  last_synced_at: null,
};
const ad = (id: string, approval: string, topics: string[], headlines: string[]) => ({
  ad_group_id: "g1",
  ad_id: id,
  type: "RESPONSIVE_SEARCH_AD",
  status: "ENABLED",
  ad_strength: "GOOD",
  approval_status: approval,
  review_status: "REVIEWED",
  policy_topics: topics,
  final_urls: ["https://example.com/implant"],
  headlines,
  descriptions: ["Uzman kadro ile implant tedavisi."],
  path1: "implant",
  path2: null,
  campaign_name: "Arama",
  ad_group_name: "İmplant",
  metrics: { ...zero, impressions: 700, clicks: 35, cost_micros: 175_000_000 },
});
const ads = [ad("1", "APPROVED", [], ["Diş İmplantı", "Ücretsiz Muayene"]), ad("2", "APPROVED_LIMITED", ["TRADEMARKS_IN_AD_TEXT"], ["Marka Klinik"])];
const conv = (id: string, name: string, primary: boolean | null, value: number | null) => ({
  conversion_action_id: id,
  name,
  status: "ENABLED",
  type: "WEBPAGE",
  category: "SUBMIT_LEAD_FORM",
  origin: "WEBSITE",
  primary_for_goal: primary,
  include_in_conversions_metric: primary,
  counting_type: "ONE_PER_CLICK",
  default_value_micros: value,
  default_currency_code: value == null ? null : "EUR",
  always_use_default_value: false,
  click_through_lookback_days: 30,
  view_through_lookback_days: 1,
});

function setup(page: React.ReactNode, handler: (u: string) => Response | undefined) {
  const fetchMock = vi.fn((u: string) => {
    const r = handler(u);
    if (r) return Promise.resolve(r);
    if (u.endsWith("/google/ads-accounts")) return Promise.resolve(Response.json([account]));
    if (u.includes("/sync/usage")) return Promise.resolve(Response.json({ operations_used_24h: 9, daily_budget: 2000 }));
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

describe("ad filter", () => {
  it("searches ad text Turkish-insensitively and isolates limited approvals", () => {
    expect(filterAds(ads, { q: "UCRETSIZ muayene", policy: "" }).map((a) => a.ad_id)).toEqual(["1"]);
    expect(filterAds(ads, { q: "", policy: "limited" }).map((a) => a.ad_id)).toEqual(["2"]);
  });
});

describe("ads and conversions pages", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("shows ad text, approval with policy topics and performance", async () => {
    setup(<AdsPage />, (u) => (u.includes("/reports/ads") ? Response.json({ ...coverage, ads }) : undefined));
    expect(await screen.findByText("Diş İmplantı | Ücretsiz Muayene")).toBeInTheDocument();
    expect(screen.getByText("Sınırlı onay")).toBeInTheDocument();
    expect(screen.getAllByText("TRADEMARKS_IN_AD_TEXT").length).toBeGreaterThan(0);
    expect(screen.getAllByText("example.com/implant").length).toBe(2);
    fireEvent.change(screen.getByLabelText("Onay"), { target: { value: "limited" } });
    await waitFor(() => expect(screen.queryByText("Diş İmplantı | Ücretsiz Muayene")).not.toBeInTheDocument());
  });

  it("lists conversion action settings with the value in its own currency", async () => {
    setup(<ConversionsPage />, (u) =>
      u.includes("/reports/conversion-actions")
        ? Response.json({ account_id: "a1", customer_id: "2222222222", account_name: "Diş Kliniği", last_synced_at: "2026-12-10T10:00:00Z", conversion_actions: [conv("8", "Randevu formu", true, 500_000_000), conv("7", "Telefon", false, null)] })
        : undefined,
    );
    expect(await screen.findByText("Randevu formu")).toBeInTheDocument();
    expect(screen.getByText("Birincil")).toBeInTheDocument();
    expect(screen.getByText("İkincil")).toBeInTheDocument();
    expect(screen.getByText(/500,00/)).toHaveTextContent("€");
    expect(screen.queryByLabelText("Tarih aralığı")).not.toBeInTheDocument();
  });

  it("says when conversion actions were never synced instead of showing an empty table", async () => {
    setup(<ConversionsPage />, (u) =>
      u.includes("/reports/conversion-actions")
        ? Response.json({ account_id: "a1", customer_id: "2222222222", account_name: null, last_synced_at: null, conversion_actions: [] })
        : undefined,
    );
    expect(await screen.findByText("Henüz senkronize edilmedi", { selector: "h3, p, div" })).toBeInTheDocument();
  });
});
