import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { ToastHost } from "@/components/ui/toast";
import { __setBackendForTests } from "@/lib/backend";
import type { Client } from "@/lib/schemas";

import { ReportsPage, reportableClients } from "./Reports";

type Init = { method?: string; body?: string; headers?: Record<string, string> } | undefined;

const profile = {
  ads_account_id: "a1",
  ga4_property_id: null,
  gtm_container_id: null,
  gbp_location_name: null,
  target_city: null,
  target_districts: [],
  service_areas: [],
  excluded_areas: [],
  monthly_budget_micros: null,
  target_cpa_micros: null,
  budget_currency: null,
  conversion_types: [],
  business_hours: {},
  services: [],
};
const client = {
  id: "c1",
  name: "Diş Kliniği",
  sector_code: null,
  phone: null,
  website: null,
  notes: null,
  archived: false,
  created_at: "2026-12-10T09:00:00Z",
  updated_at: "2026-12-10T09:00:00Z",
  tags: [],
  profile,
};
const report = {
  id: "r1",
  client_id: "c1",
  ads_account_id: "a1",
  date_from: "2026-11-10",
  date_to: "2026-12-09",
  language: "tr",
  format: "pdf",
  file_name: "dis-klinigi_2026-11-10_2026-12-09.pdf",
  bytes: 20480,
  sha256: "0".repeat(64),
  coverage_complete: false,
  created_at: "2026-12-11T09:00:00Z",
};

function setup(handler: (url: string, init: Init) => Response) {
  const fetchMock = vi.fn((u: string, init: Init) => Promise.resolve(handler(u, init)));
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <ReportsPage />
          <ToastHost />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("reports page", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("only offers active clients with a linked Ads account", () => {
    const c = (over: Partial<Client>) => ({ ...client, ...over }) as Client;
    const out = reportableClients([c({ id: "a" }), c({ id: "b", archived: true }), c({ id: "c", profile: null }), c({ id: "d", profile: { ...profile, ads_account_id: null } })]);
    expect(out.map((x) => x.id)).toEqual(["a"]);
  });

  it("shows an empty state when no client can be reported", async () => {
    setup((u) => (u.includes("/clients") ? Response.json({ items: [{ ...client, profile: null }], total: 1 }) : new Response(null, { status: 404 })));
    expect(await screen.findByText("Raporlanabilecek müşteri yok")).toBeInTheDocument();
  });

  it("creates a report and downloads it with the bearer token", async () => {
    let created = false;
    const createObjectURL = vi.fn(() => "blob:x");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const fetchMock = setup((u, init) => {
      const method = init?.method ?? "GET";
      if (u.includes("/clients")) return Response.json({ items: [client], total: 1 });
      if (u.endsWith("/report-exports") && method === "POST") {
        created = true;
        return Response.json(report, { status: 201 });
      }
      if (u.includes("/report-exports?client_id=c1")) return Response.json(created ? [report] : []);
      if (u.endsWith("/report-exports/r1/file")) return new Response("%PDF", { status: 200, headers: { "Content-Type": "application/pdf" } });
      return new Response(null, { status: 404 });
    });

    expect(await screen.findByText("Henüz rapor yok")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Biçim"), { target: { value: "pdf" } });
    fireEvent.click(screen.getByRole("button", { name: /Raporu oluştur/ }));

    const row = await screen.findByTestId("report-row");
    expect(row).toHaveTextContent("dis-klinigi_2026-11-10_2026-12-09.pdf");
    expect(row).toHaveTextContent("Eksik veri");
    expect(row).toHaveTextContent("20.0 KB");

    const post = fetchMock.mock.calls.find(([u, i]) => u.endsWith("/report-exports") && i?.method === "POST");
    expect(JSON.parse(post?.[1]?.body ?? "{}")).toMatchObject({ client_id: "c1", language: "tr", format: "pdf" });

    fireEvent.click(screen.getByRole("button", { name: /İndir/ }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    const get = fetchMock.mock.calls.find(([u]) => u.endsWith("/report-exports/r1/file"));
    expect(get?.[1]?.headers?.Authorization).toBe(`Bearer ${"x".repeat(43)}`);
    expect(get?.[0]).not.toContain("token");
    click.mockRestore();
  });

  it("shows the backend error for a manager account", async () => {
    setup((u, init) => {
      if (u.includes("/clients")) return Response.json({ items: [client], total: 1 });
      if (u.endsWith("/report-exports") && init?.method === "POST")
        return Response.json({ error: { code: "manager_account", message: "x", details: [] } }, { status: 400 });
      if (u.includes("/report-exports?")) return Response.json([]);
      return new Response(null, { status: 404 });
    });
    fireEvent.click(await screen.findByRole("button", { name: /Raporu oluştur/ }));
    expect(await screen.findByText(/Yönetici \(MCC\) hesabı raporlanmaz/)).toBeInTheDocument();
  });
});
