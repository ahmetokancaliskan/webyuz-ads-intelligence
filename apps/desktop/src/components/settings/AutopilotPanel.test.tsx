import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { __setBackendForTests } from "@/lib/backend";

import { AutopilotPanel, toggle } from "./AutopilotPanel";

type Init = { method?: string; body?: string } | undefined;

const settings = {
  language: "tr",
  theme: "system",
  operating_mode: "autopilot",
  table_density: "compact",
  ads_daily_operation_budget: 2000,
  sync_backfill_days: 30,
  auto_sync_enabled: false,
  auto_sync_interval_hours: 24,
  ai_enabled: false,
  ai_monthly_budget_usd: 10,
  autopilot_account_ids: [],
  autopilot_rules: ["ST-001"],
  autopilot_daily_limit: 5,
};
const status = {
  active: true,
  rules: ["ST-001"],
  daily_limit: 5,
  min_confidence: 0.75,
  accounts: [
    {
      account_id: "a1",
      customer_id: "2222222222",
      account_name: "Diş Kliniği",
      currency_code: "TRY",
      enrolled: false,
      used_24h: 0,
      last_synced_at: null,
      data_fresh: false,
      candidates: [{ fingerprint: "f1", rule_id: "ST-001", entity_label: "diş hekimi iş ilanı", confidence: 0.8, impact_high_micros: 20_000_000 }],
    },
  ],
};

describe("autopilot settings", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("shows what it would do and enrols an account only on a tick", async () => {
    const patches: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((u: string, i: Init) => {
        if (u.endsWith("/settings") && i?.method === "PATCH") {
          patches.push(JSON.parse(i.body ?? "{}"));
          return Promise.resolve(Response.json({ ...settings, ...JSON.parse(i.body ?? "{}") }));
        }
        if (u.endsWith("/settings")) return Promise.resolve(Response.json(settings));
        if (u.endsWith("/autopilot")) return Promise.resolve(Response.json(status));
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );
    render(
      <QueryClientProvider client={createQueryClient()}>
        <AutopilotPanel />
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/“diş hekimi iş ilanı”/)).toBeInTheDocument();
    expect(screen.getByText(/Şu an uygulanabilecek: 1/)).toBeInTheDocument();
    expect(screen.getByText("Veri eski")).toBeInTheDocument();
    expect(screen.getByText(/bütçe, teklif, hedefleme/i)).toBeInTheDocument();
    expect(patches).toEqual([]);
    const box = screen.getByText("Diş Kliniği").closest("label")?.querySelector("input");
    fireEvent.click(box as HTMLInputElement);
    await waitFor(() => expect(patches).toEqual([{ autopilot_account_ids: ["a1"] }]));
  });
});

describe("toggle", () => {
  it("adds once and removes", () => {
    expect(toggle(["a"], "a", true)).toEqual(["a"]);
    expect(toggle(["a"], "b", true)).toEqual(["a", "b"]);
    expect(toggle(["a", "b"], "a", false)).toEqual(["b"]);
  });
});
