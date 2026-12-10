import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { TooltipProvider } from "@/components/ui/overlay";
import { __setBackendForTests } from "@/lib/backend";

import { ClientsPage } from "./Clients";

function respond(url: string): Response {
  if (url.includes("/settings")) return Response.json({ language: "tr", theme: "system", operating_mode: "audit", table_density: "compact" });
  if (url.includes("/sectors")) return Response.json([{ code: "taxi", name_tr: "Taksi", name_en: "Taxi" }]);
  if (url.includes("/clients")) return Response.json({ items: [], total: 0 });
  return new Response(null, { status: 404 });
}

describe("clients page", () => {
  beforeEach(() => {
    __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) });
    vi.stubGlobal("fetch", vi.fn((u: string) => Promise.resolve(respond(u))));
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("shows the empty state with a create action", async () => {
    render(
      <QueryClientProvider client={createQueryClient()}>
        <TooltipProvider>
          <MemoryRouter>
            <ClientsPage />
          </MemoryRouter>
        </TooltipProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Henüz müşteri yok")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Yeni müşteri/ }).length).toBeGreaterThan(0);
  });
});
