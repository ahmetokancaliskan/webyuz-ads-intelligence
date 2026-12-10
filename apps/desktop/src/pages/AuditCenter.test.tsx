import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import i18n from "@/i18n";
import { __setBackendForTests } from "@/lib/backend";

import { AuditCenterPage, filterFindings, formatEvidence } from "./AuditCenter";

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
const finding = (rule: string, severity: string, evidence: Record<string, unknown>, state: string | null = null, impact: number | null = null) => ({
  fingerprint: `${rule}|x|1`,
  rule_id: rule,
  rule_version: 1,
  category: rule.split("-")[0],
  severity,
  confidence: 0.8,
  entity_type: "search_term",
  entity_id: "1",
  entity_label: rule === "ST-001" ? "diş hekimi iş ilanı" : "Arama",
  evidence,
  impact_low_micros: impact == null ? null : impact / 2,
  impact_high_micros: impact,
  state,
  snooze_until: null,
});
const run = {
  id: "r1",
  account_id: "a1",
  currency_code: "TRY",
  started_at: "2026-12-10T11:00:00Z",
  date_from: "2026-11-11",
  date_to: "2026-12-10",
  rule_set_version: "abc",
  health_score: 72,
  coverage: 0.9,
  category_scores: { CNV: 40, KW: 90, ST: 85, CMP: 100, BUD: 100, AD: 80, LOC: null, TEC: null },
  skipped_rules: [{ rule_id: "BUD-001", reason: "missing_data" }],
  rules_run: 34,
  findings: [
    finding("ST-001", "high", { matched: "is ilani", cost_micros: 20_000_000, clicks: 5 }, null, 20_000_000),
    finding("CNV-001", "critical", { actions_total: 0 }),
    finding("AD-005", "low", { ad_strength: "POOR" }, "rejected"),
  ],
};

function setup(handler: (u: string, init?: RequestInit) => Response | undefined) {
  const fetchMock = vi.fn((u: string, init?: RequestInit) => {
    const r = handler(u, init);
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
        <MemoryRouter>
          <AuditCenterPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("audit helpers", () => {
  it("formats money in the evidence's own currency, ratios as percent", () => {
    const t = i18n.t.bind(i18n);
    const v = formatEvidence({ default_value_micros: 500_000_000, currency: "EUR", visible_share: 0.25, many_per_click: true }, "TRY", "tr-TR", t);
    expect(v.default_value_micros).toContain("€");
    expect(v.visible_share).toBe("25 %");
    expect(v.many_per_click).toBe("evet");
  });

  it("filters by decision state and category", () => {
    const fs = run.findings as Parameters<typeof filterFindings>[0];
    expect(filterFindings(fs, "open", "").map((f) => f.rule_id)).toEqual(["ST-001", "CNV-001"]);
    expect(filterFindings(fs, "rejected", "").map((f) => f.rule_id)).toEqual(["AD-005"]);
    expect(filterFindings(fs, "all", "CNV").map((f) => f.rule_id)).toEqual(["CNV-001"]);
  });
});

describe("audit center page", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("offers to run when the account was never audited, then shows score and findings by severity", async () => {
    let ran = false;
    const fetchMock = setup((u, init) => {
      if (u.includes("/audit/latest")) return Response.json(ran ? run : null);
      if (u.endsWith("/audit/run") && init?.method === "POST") {
        ran = true;
        return Response.json(run);
      }
      return undefined;
    });
    expect(await screen.findByText("Bu hesap henüz denetlenmedi")).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /Denetimi çalıştır/ })[0] as HTMLElement);
    expect(await screen.findByTestId("health-score")).toHaveTextContent("72");
    expect(fetchMock.mock.calls.some(([u, i]) => String(u).endsWith("/audit/run") && i?.method === "POST")).toBe(true);
    const rows = screen.getAllByTestId("finding");
    expect(rows).toHaveLength(2); // the rejected one is hidden under "Açık"
    expect(rows[0]).toHaveTextContent("Etkin dönüşüm işlemi yok"); // critical first
    expect(rows[1]).toHaveTextContent("“is ilani” ifadesi geçiyor: 5 tıklama");
    expect(rows[1]).toHaveTextContent("Tahmini etki");
    expect(screen.getAllByText("Puanlanmadı")).toHaveLength(2);
    expect(screen.getByText("Atlanan kurallar (1)")).toBeInTheDocument();
  });

  it("says there is not enough data instead of a score", async () => {
    setup((u) => (u.includes("/audit/latest") ? Response.json({ ...run, health_score: null, coverage: 0.4 }) : undefined));
    expect(await screen.findByText("Yetersiz veri")).toBeInTheDocument();
    expect(screen.queryByTestId("health-score")).not.toBeInTheDocument();
  });

  it("records a decision without touching the ad account", async () => {
    const fetchMock = setup((u, init) => {
      if (u.includes("/audit/latest")) return Response.json(run);
      if (u.endsWith("/audit/findings/state") && init?.method === "PUT") return new Response(null, { status: 204 });
      return undefined;
    });
    await screen.findAllByTestId("finding");
    fireEvent.click(screen.getAllByRole("button", { name: /30 gün ertele/ })[0] as HTMLElement);
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/audit/findings/state"))).toBe(true));
    const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/audit/findings/state"));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ account_id: "a1", fingerprint: "CNV-001|x|1", status: "snoozed", snooze_days: 30 });
  });
});
