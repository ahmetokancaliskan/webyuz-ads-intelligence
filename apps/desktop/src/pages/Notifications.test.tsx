import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { __setBackendForTests } from "@/lib/backend";

import { NotificationsPage } from "./Notifications";

type Init = { method?: string; body?: string } | undefined;

const items = [
  { key: "needs_reauth:c1", kind: "needs_reauth", severity: "danger", params: { email: "ajans@example.com" }, entity_type: "google_connection", entity_id: "c1", since: null, read: false },
  { key: "sync_failed:a1:j1", kind: "sync_failed", severity: "warning", params: { account: "Diş Kliniği", code: "ads:x" }, entity_type: "ads_account", entity_id: "a1", since: null, read: true },
];

describe("notifications page", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) }));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("renders localized alerts with a way to fix them and marks them read", async () => {
    const fetchMock = vi.fn((u: string, i: Init) => {
      if (u.endsWith("/notifications/read") && i?.method === "POST") return Promise.resolve(Response.json({ marked: 1 }));
      if (u.endsWith("/notifications")) return Promise.resolve(Response.json({ unread: 1, items }));
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter>
          <NotificationsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("ajans@example.com için yeniden yetkilendirme gerekiyor")).toBeInTheDocument();
    expect(screen.getByText("Diş Kliniği senkronize edilemedi")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Google Hesapları" })).toHaveAttribute("href", "/google-accounts");
    expect(screen.getAllByRole("button", { name: "Okundu" })).toHaveLength(1); // the read one has none
    fireEvent.click(screen.getByRole("button", { name: "Okundu" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u, i]) => u.endsWith("/notifications/read") && i?.method === "POST");
      expect(call?.[1]?.body).toBe(JSON.stringify({ keys: ["needs_reauth:c1"] }));
    });
  });
});
