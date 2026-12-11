import { QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { ANALYTICS_SCOPE, GoogleAccountsPage, measurementAccess, TAGMANAGER_SCOPE } from "./GoogleAccounts";

type Init = { method?: string } | undefined;

const kinds = [
  "google_ads_developer_token",
  "google_oauth_client_id",
  "google_oauth_client_secret",
];
const creds = (configured: boolean) => ({
  secure_store_available: true,
  backend: "Windows",
  items: kinds.map((kind) => ({ kind, configured, updated_at: null })),
});
const connection = {
  id: "c1",
  email: "ajans@example.com",
  status: "active",
  granted_scopes: [],
  last_checked_at: null,
  last_discovered_at: "2026-12-10T10:00:00Z",
  last_error_code: null,
  created_at: "2026-12-10T09:00:00Z",
  account_count: 2,
};
const account = {
  id: "a1",
  customer_id: "2222222222",
  descriptive_name: "Diş Kliniği",
  currency_code: "TRY",
  time_zone: "Europe/Istanbul",
  is_manager: false,
  is_test_account: false,
  status: "ENABLED",
  access: [
    {
      connection_id: "c1",
      connection_email: "ajans@example.com",
      login_customer_id: "1111111111",
      hidden: false,
      last_verified_at: null,
    },
  ],
};

function setup(handler: (url: string, init: Init) => Response) {
  const fetchMock = vi.fn((u: string, init: Init) =>
    Promise.resolve(handler(u, init)),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <GoogleAccountsPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("google accounts page", () => {
  beforeEach(() =>
    __setBackendForTests({
      baseUrl: "http://127.0.0.1:1",
      token: "x".repeat(43),
    }),
  );
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("disables connecting until the OAuth client is configured", async () => {
    setup((u) => {
      if (u.endsWith("/credentials")) return Response.json(creds(false));
      if (
        u.endsWith("/google/connections") ||
        u.endsWith("/google/ads-accounts")
      )
        return Response.json([]);
      return new Response(null, { status: 404 });
    });
    expect(
      await screen.findByText("Bağlı Google hesabı yok."),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Google hesabı bağla/ }),
      ).toBeDisabled(),
    );
  });

  it("lists connections and accounts with their access path", async () => {
    setup((u) => {
      if (u.endsWith("/credentials")) return Response.json(creds(true));
      if (u.endsWith("/google/connections")) return Response.json([connection]);
      if (u.endsWith("/google/ads-accounts")) return Response.json([account]);
      return new Response(null, { status: 404 });
    });
    expect(await screen.findByText("ajans@example.com")).toBeInTheDocument();
    expect(screen.getAllByText("Etkin")).toHaveLength(2); // connection + account status
    expect(await screen.findByText("Diş Kliniği")).toBeInTheDocument();
    expect(screen.getByText("222-222-2222")).toBeInTheDocument();
    expect(
      screen.getByText("MCC 111-111-1111 üzerinden (ajans@example.com)"),
    ).toBeInTheDocument();
  });

  it("runs the authorization flow and then discovers accounts", async () => {
    let flowPolls = 0;
    const fetchMock = setup((u, init) => {
      const method = init?.method ?? "GET";
      if (u.endsWith("/credentials")) return Response.json(creds(true));
      if (u.endsWith("/google/connections/authorize") && method === "POST")
        return Response.json(
          {
            flow_id: "f1",
            authorization_url:
              "https://accounts.google.com/o/oauth2/v2/auth?x=1",
            browser_opened: true,
          },
          { status: 201 },
        );
      if (u.endsWith("/google/connections/authorize/f1"))
        return Response.json({
          flow_id: "f1",
          status: ++flowPolls > 1 ? "completed" : "pending",
          error_code: null,
          connection_id: flowPolls > 1 ? "c1" : null,
        });
      if (u.endsWith("/google/connections/c1/discover"))
        return Response.json({
          accessible: 1,
          accounts_total: 1,
          new_accounts: 1,
          removed_paths: 0,
          failed: [],
          operations_used: 2,
        });
      if (u.endsWith("/google/connections")) return Response.json([]);
      if (u.endsWith("/google/ads-accounts")) return Response.json([]);
      return new Response(null, { status: 404 });
    });
    const button = await screen.findByRole("button", {
      name: /Google hesabı bağla/,
    });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    expect(
      await screen.findByText("Tarayıcıda Google onayı bekleniyor…"),
    ).toBeInTheDocument();
    await waitFor(
      () =>
        expect(
          fetchMock.mock.calls.some(
            ([u, i]) => u.endsWith("/c1/discover") && i?.method === "POST",
          ),
        ).toBe(true),
      { timeout: 4000 },
    );
    expect(
      screen.queryByText("Tarayıcıda Google onayı bekleniyor…"),
    ).not.toBeInTheDocument();
  });

  it("adds optional read-only GA4 and Tag Manager access without rediscovery", async () => {
    let polls = 0;
    const fetchMock = setup((u, init) => {
      const method = init?.method ?? "GET";
      if (u.endsWith("/credentials")) return Response.json(creds(true));
      if (u.endsWith("/google/connections/c1/authorize-measurement") && method === "POST")
        return Response.json({ flow_id: "m1", authorization_url: "https://accounts.google.com/o/oauth2/v2/auth?y=1", browser_opened: true }, { status: 201 });
      if (u.endsWith("/google/connections/authorize/m1"))
        return Response.json({ flow_id: "m1", status: ++polls > 1 ? "completed" : "pending", error_code: null, connection_id: polls > 1 ? "c1" : null });
      if (u.endsWith("/google/connections")) return Response.json([connection]);
      if (u.endsWith("/google/ads-accounts")) return Response.json([]);
      return new Response(null, { status: 404 });
    });
    expect(await screen.findByTestId("measurement-access")).toHaveTextContent("GA4: izin yok · Tag Manager: izin yok");
    const button = await screen.findByRole("button", { name: /Analytics ve Tag Manager erişimi ekle/ });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    expect(await screen.findByText("Tarayıcıda Google onayı bekleniyor…")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Tarayıcıda Google onayı bekleniyor…")).not.toBeInTheDocument(), { timeout: 4000 });
    expect(polls).toBeGreaterThan(1);
    expect(fetchMock.mock.calls.some(([u]) => u.endsWith("/discover"))).toBe(false);
  });

  it("reads granted measurement scopes", () => {
    expect(measurementAccess({ granted_scopes: [ANALYTICS_SCOPE] })).toEqual({ ga4: true, gtm: false });
    expect(measurementAccess({ granted_scopes: [ANALYTICS_SCOPE, TAGMANAGER_SCOPE] })).toEqual({ ga4: true, gtm: true });
  });
});
