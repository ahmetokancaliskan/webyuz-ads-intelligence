import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { __setBackendForTests } from "@/lib/backend";

import { DiagnosticsPanel } from "./DiagnosticsPanel";

type Init = { method?: string; body?: string } | undefined;

const account = {
  id: "a1",
  customer_id: "2222221234",
  descriptive_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  is_manager: false,
  is_test_account: false,
  status: "ENABLED",
  last_synced_at: null,
  access: [],
};
const manager = { ...account, id: "m1", customer_id: "1111111111", descriptive_name: "Ajans MCC", is_manager: true };
const report = {
  source: "google_ads",
  api_version: "v26",
  account_ref: "…1234",
  day: "2026-12-10",
  started_at: "2026-12-11T21:00:00Z",
  operations_used: 13,
  ok: 11,
  failed: 1,
  checks: [
    { name: "campaign", status: "ok", rows: 4, code: null, detail: null, ms: 210 },
    { name: "invalid_clicks", status: "error", rows: null, code: "query_error", detail: "Unrecognized field", ms: 95 },
  ],
  text: "WebYüz canlı doğrulama raporu\n…1234",
};

describe("live diagnostics settings", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("runs the Google check for a chosen account and shows each answer", async () => {
    const posts: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((u: string, i: Init) => {
        if (u.endsWith("/diagnostics/google") && i?.method === "POST") {
          posts.push(JSON.parse(i.body ?? "{}"));
          return Promise.resolve(Response.json(report));
        }
        if (u.endsWith("/google/ads-accounts")) return Promise.resolve(Response.json([manager, account]));
        if (u.endsWith("/meta/status"))
          return Promise.resolve(Response.json({ token_configured: false, secure_store_available: true, api_version: "v27.0", accounts: 0, visible_accounts: 0 }));
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(
      <QueryClientProvider client={createQueryClient()}>
        <DiagnosticsPanel />
      </QueryClientProvider>,
    );
    const select = await screen.findByLabelText("Google Ads hesabı");
    await waitFor(() => expect(within(select).getByText(/Diş Kliniği/)).toBeInTheDocument());
    // Manager accounts have no campaigns: they are not offered.
    expect(within(select).queryByText(/Ajans MCC/)).toBeNull();
    expect(screen.getByText(/13 işlem/)).toBeInTheDocument();
    expect(screen.getByText(/sistem kullanıcısı anahtarını/)).toBeInTheDocument();
    const [googleRun] = screen.getAllByRole("button", { name: /Doğrulamayı çalıştır/ });
    expect(googleRun).toBeDisabled();
    fireEvent.change(select, { target: { value: "a1" } });
    fireEvent.click(googleRun as HTMLElement);
    expect(await screen.findByText("11 başarılı, 1 hatalı")).toBeInTheDocument();
    expect(posts).toEqual([{ account_id: "a1" }]);
    expect(screen.getByText("Geçersiz tıklamalar")).toBeInTheDocument();
    expect(screen.getByText("query_error")).toBeInTheDocument();
    expect(screen.getByText("Unrecognized field")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Raporu kopyala/ }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(report.text));
  });
});
