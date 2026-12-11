import { cleanup, render, screen } from "@testing-library/react";
import i18n from "i18next";
import { afterEach, describe, expect, it } from "vitest";

import type { Client, SiteAudit } from "@/lib/schemas";

import { AuditResult, auditableClients, fieldValue, siteEvidence } from "./WebsiteAudit";

const client = (over: Partial<Client>): Client => ({ id: "c", name: "C", website: null, archived: false, profile: null, ...over }) as Client;

const audit: SiteAudit = {
  id: "s1",
  client_id: "c1",
  ads_account_id: null,
  start_url: "https://ornek.com/",
  status: "succeeded",
  error_code: null,
  created_at: "2026-12-11T09:00:00Z",
  started_at: "2026-12-11T09:00:01Z",
  finished_at: "2026-12-11T09:00:20Z",
  requests: 4,
  with_pagespeed: true,
  with_measurement: true,
  measurement: {
    ga4_property_id: "123456789",
    gtm_container_id: "GTM-ABC1234",
    requests: 6,
    ga4_error: null,
    gtm_error: null,
    ga4: {
      property_id: "123456789",
      via: "ajans@example.com",
      key_events: [],
      ads_links: [{ customer_id: "5555555555", manager: false }],
      traffic: { row_count: 1, rows: [{ source: "google", medium: "organic", campaign: "(organic)", sessions: 40, engaged_sessions: 30, key_events: 2 }], sessions: 40, key_events: 2, google_cpc_sessions: 0, rows_complete: true },
    },
    gtm: {
      public_id: "GTM-ABC1234",
      name: "Site",
      via: "ajans@example.com",
      live: { version_id: "12", version_name: "", tags: [{ name: "Ads dönüşüm", type: "awct", paused: true }], triggers: 3, variables: 4 },
    },
  },
  findings: [
    { rule_id: "MSR-007", severity: "high", url: "GTM-ABC1234", evidence: { container: "GTM-ABC1234", count: 1 } },
    { rule_id: "WEB-012", severity: "medium", url: "https://ornek.com/", evidence: { count: 2 } },
    { rule_id: "WEB-001", severity: "critical", url: "https://ornek.com/kampanya", evidence: { status: 404, error: null, source: "ad" } },
  ],
  pagespeed: {
    with_key: false,
    error: "psi_quota_exceeded",
    pages: [
      {
        url: "https://ornek.com/",
        mobile: {
          strategy: "MOBILE",
          analyzed_at: "2026-12-11T09:00:10Z",
          scores: { performance: 42, seo: 91, accessibility: 88, best_practices: 100 },
          lab: { lcp_ms: 4200, tbt_ms: 300, cls: 0.12 },
          field: { overall: "SLOW", origin_fallback: true, metrics: { CUMULATIVE_LAYOUT_SHIFT_SCORE: { p75: 5, category: "FAST" } } },
        },
        desktop_error: "psi_timeout",
      },
    ],
  },
  pages: [
    {
      source: "site",
      is_home: true,
      url: "https://ornek.com/",
      final_url: "https://ornek.com/",
      status_code: 200,
      error_code: null,
      redirects: [],
      elapsed_ms: 320,
      bytes: 12000,
      facts: { title: "Örnek", viewport: "width=device-width", gtm_ids: ["GTM-ABC123"], ga4_ids: [], ads_ids: ["AW-123456789"], conversion_event: false, tel_links: [], forms: 0, whatsapp_links: 0 },
    },
    { source: "ad", is_home: false, url: "https://ornek.com/kampanya", final_url: "https://ornek.com/kampanya", status_code: 404, error_code: null, redirects: [], elapsed_ms: 100, bytes: 0, facts: null },
    { source: "site", is_home: false, url: "http://10.0.0.1/", final_url: "http://10.0.0.1/", status_code: null, error_code: "blocked:address_not_allowed", redirects: [], elapsed_ms: 0, bytes: 0, facts: null },
  ],
};

describe("website audit", () => {
  afterEach(cleanup);

  it("lists only clients with a website or a linked Ads account", () => {
    const out = auditableClients([
      client({ id: "a", website: "https://a.com" }),
      client({ id: "b" }),
      client({ id: "c", website: "https://c.com", archived: true }),
      client({ id: "d", profile: { ads_account_id: "x" } as Client["profile"] }),
    ]);
    expect(out.map((c) => c.id)).toEqual(["a", "d"]);
  });

  it("formats evidence and field values", () => {
    const t = i18n.t.bind(i18n);
    const ev = siteEvidence({ rule_id: "WEB-017", severity: "high", url: "u", evidence: { metrics: "LARGEST_CONTENTFUL_PAINT_MS, INTERACTION_TO_NEXT_PAINT", origin_fallback: true, error: "blocked:host_not_allowed", n: null } }, t, "tr-TR");
    expect(ev).toEqual({ metrics: "LCP, INP", origin_fallback: "Evet", error: "Yerel veya iç ağ adresi engellendi", n: "—" });
    expect(fieldValue("CUMULATIVE_LAYOUT_SHIFT_SCORE", 5, "en-GB")).toBe("0.05");
    expect(fieldValue("LARGEST_CONTENTFUL_PAINT_MS", 2400, "en-GB")).toBe("2,400 ms");
    expect(fieldValue("INTERACTION_TO_NEXT_PAINT", null, "en-GB")).toBe("—");
  });

  it("renders findings by severity, PageSpeed and the page list", () => {
    const { container } = render(<AuditResult a={audit} locale="tr-TR" />);
    const rows = screen.getAllByTestId("site-finding");
    expect(rows.map((r) => r.textContent ?? "")).toEqual([
      expect.stringMatching(/Sayfa açılmıyor.*durum: 404/),
      expect.stringMatching(/Google Ads dönüşüm etiketleri duraklatılmış.*1 Google Ads dönüşüm etiketinin hepsi/),
      expect.stringMatching(/Güvensiz içerik/),
    ]);
    expect(container.textContent).toMatch(/Key event'ler: yok/);
    expect(container.textContent).toMatch(/555-555-5555/);
    expect(container.textContent).toMatch(/google \/ cpc oturumu 0/);
    expect(container.textContent).toMatch(/Ads dönüşümGoogle Ads dönüşümduraklatılmış/);
    expect(container.textContent).toMatch(/PageSpeed kotası doldu/);
    expect(container.textContent).toMatch(/Anahtarsız ölçüldü/);
    expect(container.textContent).toMatch(/Masaüstü: PageSpeed ölçümü zaman aşımına uğradı/);
    expect(container.textContent).toMatch(/site geneli/);
    expect(container.textContent).toMatch(/CLS 0,05 iyi/);
    expect(container.textContent).toMatch(/GTM-ABC123, AW-123456789/);
    expect(container.textContent).toMatch(/Özel veya yerel IP adresi engellendi/);
    expect(screen.getByText("42")).toHaveClass("text-danger");
  });
});
