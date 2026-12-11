import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "./api";
import { __setBackendForTests, onBackendLost } from "./backend";

const settings = { language: "tr", theme: "system", operating_mode: "audit", table_density: "compact" };

describe("api client", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:5555", token: "t".repeat(43) }));
  afterEach(() => {
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("sends the bearer token, no cookies, no cache", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(settings), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await api.getSettings();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:5555/api/v1/settings");
    expect((init.headers as Record<string, string>).Authorization).toBe(`Bearer ${"t".repeat(43)}`);
    expect(init.credentials).toBe("omit");
    expect(init.cache).toBe("no-store");
  });

  it("rejects responses that do not match the schema", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ ...settings, operating_mode: "yolo" }))));
    await expect(api.getSettings()).rejects.toThrow();
  });

  it("maps backend errors to ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: "unknown_sector", message: "Bilinmeyen sektör." } }), { status: 400 })),
    );
    const err = await api.createClient({ name: "x" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("unknown_sector");
    expect((err as ApiError).status).toBe(400);
  });

  it("URL-encodes path parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 202 }));
    vi.stubGlobal("fetch", fetchMock);
    await api.stageRestore("../../etc/passwd");
    expect(fetchMock.mock.calls[0]?.[0]).toBe("http://127.0.0.1:5555/api/v1/maintenance/backups/..%2F..%2Fetc%2Fpasswd/restore");
  });

  it("reports a lost backend on network failure and on a rejected token", async () => {
    const lost = vi.fn();
    const off = onBackendLost(lost);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = await api.getSettings().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("backend_unreachable");
    expect(lost).toHaveBeenCalledTimes(1);

    __setBackendForTests({ baseUrl: "http://127.0.0.1:5555", token: "t".repeat(43) });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: "unauthorized", message: "x" } }), { status: 401 })));
    await api.getSettings().catch(() => undefined);
    expect(lost).toHaveBeenCalledTimes(2);
    off();
  });
});
