import { describe, expect, it } from "vitest";

import { en } from "@/i18n/en";
import { tr } from "@/i18n/tr";

import { MODULES, NAV_GROUPS } from "./modules";

describe("module registry", () => {
  it("has the 18 navigation entries from the product spec plus Meta Ads (Phase 8), in order", () => {
    expect(MODULES.map((m) => tr.nav[m.id as keyof typeof tr.nav])).toEqual([
      "Genel Bakış", "Müşteriler", "Google Hesapları", "Kampanyalar", "Anahtar Kelimeler", "Arama Terimleri", "Reklamlar",
      "Dönüşümler", "Denetim Merkezi", "Optimizasyon Önerileri", "Bütçe Analizi", "Yapay Zekâ Analizi", "Web Sitesi Denetimi",
      "Click Fraud", "Meta Ads", "Raporlar", "İşlem Geçmişi", "Bildirimler", "Ayarlar",
    ]);
  });
  it("every planned module names its phase", () => {
    for (const m of MODULES.filter((x) => x.status === "planned")) expect(m.phase).toBeGreaterThanOrEqual(2);
  });
  it("every module is in exactly one nav group and has EN text", () => {
    const grouped = NAV_GROUPS.flatMap((g) => g.modules);
    expect(new Set(grouped).size).toBe(grouped.length);
    expect(new Set(grouped)).toEqual(new Set(MODULES.map((m) => m.id)));
    for (const m of MODULES) expect(en.nav[m.id as keyof typeof en.nav]).toBeTruthy();
  });
});
