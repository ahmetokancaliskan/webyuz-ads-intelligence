import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { BudgetPage, pacingState } from "./Budget";
import { RecommendationsPage } from "./Recommendations";

const finding = (rule: string, severity: string, evidence: Record<string, unknown>) => ({
  fingerprint: `${rule}|campaign|11`,
  rule_id: rule,
  rule_version: 1,
  category: rule.split("-")[0],
  severity,
  confidence: 0.9,
  entity_type: "campaign",
  entity_id: "11",
  entity_label: "Arama",
  evidence,
  impact_low_micros: null,
  impact_high_micros: null,
  state: null,
  snooze_until: null,
});
const item = (account: string, name: string, currency: string, f: ReturnType<typeof finding>) => ({
  account_id: account,
  account_name: name,
  customer_id: "2222222222",
  currency_code: currency,
  audited_at: "2026-12-10T11:00:00Z",
  finding: f,
});
const inbox = {
  accounts_audited: 2,
  total: 2,
  items: [
    item("a1", "Diş Kliniği", "TRY", finding("CMP-007", "critical", { bidding_strategy: "TARGET_CPA" })),
    item("a2", "Hotel Berlin", "EUR", finding("BUD-007", "medium", { cpa_micros: 30_000_000, cpa_before_micros: 20_000_000 })),
  ],
};
const budgetRow = (over: Record<string, unknown>) => ({
  account_id: "a1",
  customer_id: "2222222222",
  account_name: "Diş Kliniği",
  client_name: "Diş Kliniği",
  currency_code: "TRY",
  today: "2026-12-10",
  days_in_month: 31,
  elapsed_days: 10,
  month_covered: true,
  mtd_cost_micros: 10_000_000_000,
  projected_micros: 31_000_000_000,
  daily_budget_micros: 1_000_000_000,
  monthly_budget_micros: 25_000_000_000,
  budget_currency_mismatch: false,
  pacing: 1.24,
  limited_campaigns: [{ campaign_id: "11", name: "Implant Arama", budget_micros: 500_000_000, impression_share: 0.5, budget_lost: 0.3 }],
  ...over,
});

function setup(page: React.ReactNode, handler: (u: string, init?: RequestInit) => Response | undefined) {
  const fetchMock = vi.fn((u: string, init?: RequestInit) => Promise.resolve(handler(u, init) ?? new Response(null, { status: 404 })));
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

describe("pacing state", () => {
  it("flags over and under pacing only with a projection", () => {
    expect(pacingState(1.24)).toBe("over");
    expect(pacingState(0.5)).toBe("under");
    expect(pacingState(1)).toBe("ok");
    expect(pacingState(null)).toBeNull();
  });
});

describe("recommendations and budget pages", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("lists findings of all accounts, money in each account's currency, and filters by account", async () => {
    setup(<RecommendationsPage />, (u) => (u.includes("/audit/findings") ? Response.json(inbox) : undefined));
    const rows = await screen.findAllByTestId("finding");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Diş Kliniği");
    expect(rows[0]).toHaveTextContent("Hedef CPA");
    expect(rows[1]).toHaveTextContent("€");
    fireEvent.change(screen.getByLabelText("Reklam hesabı"), { target: { value: "a2" } });
    await waitFor(() => expect(screen.getAllByTestId("finding")).toHaveLength(1));
  });

  it("tells the user to audit first when nothing was audited", async () => {
    setup(<RecommendationsPage />, (u) => (u.includes("/audit/findings") ? Response.json({ accounts_audited: 0, total: 0, items: [] }) : undefined));
    expect(await screen.findByText("Henüz denetlenmiş hesap yok")).toBeInTheDocument();
  });

  it("shows pacing against the client budget and never compares other currencies", async () => {
    setup(<BudgetPage />, (u) =>
      u.includes("/reports/budget")
        ? Response.json({
            accounts: [
              budgetRow({}),
              budgetRow({ account_id: "a2", account_name: "Hotel", currency_code: "EUR", monthly_budget_micros: null, budget_currency_mismatch: true, pacing: null, limited_campaigns: [] }),
            ],
          })
        : undefined,
    );
    const rows = await screen.findAllByTestId("budget-row");
    expect(rows[0]).toHaveTextContent("aşacak");
    expect(rows[0]).toHaveTextContent("124 %");
    expect(rows[1]).toHaveTextContent("farklı para birimi");
    expect(rows[1]).not.toHaveTextContent("aşacak");
    expect(screen.getByText("Implant Arama")).toBeInTheDocument();
  });
});
