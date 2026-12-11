import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/App";
import { __setBackendForTests, reportBackendLost } from "@/lib/backend";

import { BackendGate } from "./BackendGate";

let calls = 0;
function Probe() {
  const q = useQuery({ queryKey: ["probe"], queryFn: () => ++calls, staleTime: Infinity });
  return <div>probe {q.data}</div>;
}

describe("backend gate", () => {
  afterEach(() => {
    cleanup();
    __setBackendForTests(null);
    vi.unstubAllEnvs();
  });

  it("reconnects after the backend is lost and refreshes the data", async () => {
    calls = 0;
    __setBackendForTests({ baseUrl: "http://127.0.0.1:1", token: "x".repeat(43) });
    render(
      <QueryClientProvider client={createQueryClient()}>
        <BackendGate>
          <Probe />
        </BackendGate>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("probe 1")).toBeInTheDocument();
    // Browser dev mode: the env vars give the (same) backend back.
    vi.stubEnv("VITE_DEV_BACKEND_PORT", "1");
    vi.stubEnv("VITE_DEV_BACKEND_TOKEN", "y".repeat(43));
    reportBackendLost();
    await waitFor(() => expect(screen.getByText("probe 2")).toBeInTheDocument());
  });
});
