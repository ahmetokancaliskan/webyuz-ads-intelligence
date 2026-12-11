import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, headerSafe } from "@/lib/api";
import { __setBackendForTests } from "@/lib/backend";

import { passphraseProblem } from "./BackupTransfer";

describe("encrypted backup transfer", () => {
  beforeEach(() => __setBackendForTests({ baseUrl: "http://127.0.0.1:5555", token: "t".repeat(43) }));
  afterEach(() => {
    vi.unstubAllGlobals();
    __setBackendForTests(null);
  });

  it("validates a new passphrase", () => {
    expect(passphraseProblem("kısa", "kısa")).toBe("settings.transfer.tooShort");
    expect(passphraseProblem("uzun-bir-parola-1", "uzun-bir-parola-2")).toBe("settings.transfer.mismatch");
    expect(passphraseProblem("uzun-bir-parola-1", "uzun-bir-parola-1")).toBeNull();
  });

  it("encodes Turkish passphrases for a Latin-1 header", () => {
    const h = headerSafe("şifre-ğüİ");
    expect(h).toMatch(/^[A-Za-z0-9_-]+$/);
    const back = new TextDecoder().decode(Uint8Array.from(atob(h.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0)));
    expect(back).toBe("şifre-ğüİ");
  });

  it("uploads the file as the body and the passphrase only in the header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ name: "webyuz-20261211T100000Z-imported.db", size_bytes: 10, created_at: "2026-12-11T10:00:00Z" }), { status: 201 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new Blob(["WYZBAK1\n..."]);
    const b = await api.importBackup(file, "uzun-bir-parola-1");
    expect(b.name).toContain("imported");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:5555/api/v1/maintenance/backups/import");
    expect(url).not.toContain("parola");
    expect(init.body).toBe(file);
    expect((init.headers as Record<string, string>)["X-Backup-Passphrase"]).toBe(headerSafe("uzun-bir-parola-1"));
  });
});
