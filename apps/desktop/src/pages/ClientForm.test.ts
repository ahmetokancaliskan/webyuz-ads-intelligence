import { describe, expect, it } from "vitest";

import { clientFormSchema } from "@/lib/schemas";

import { toPayload } from "./ClientForm";

const base = {
  name: "  Eğriçam Taksi ",
  sector_code: "taxi",
  phone: "",
  website: "",
  tags: "VIP, Antalya",
  target_city: "Antalya",
  target_districts: "Muratpaşa, Konyaaltı",
  excluded_areas: "",
  services: "",
  monthly_budget: "15.000",
  target_cpa: "",
  budget_currency: "TRY",
  ga4_property_id: "",
  gtm_container_id: "gtm-abc1234",
  ads_account_id: "a1",
  hours_weekdays: "09:00-18:00",
  hours_saturday: "",
  hours_sunday: "",
  notes: "",
};

describe("client form", () => {
  it("builds a clean payload with micros and lists", () => {
    const p = toPayload(base, null);
    expect(p.name).toBe("Eğriçam Taksi");
    expect(p.phone).toBeNull();
    expect(p.tags).toEqual(["VIP", "Antalya"]);
    expect(p.profile.target_districts).toEqual(["Muratpaşa", "Konyaaltı"]);
    expect(p.profile.monthly_budget_micros).toBe(15_000_000_000);
    expect(p.profile.target_cpa_micros).toBeNull();
    expect(p.profile.gtm_container_id).toBe("GTM-ABC1234");
    expect(p.profile.ads_account_id).toBe("a1");
    expect(p.profile.business_hours).toEqual({
      mon: [{ open: "09:00", close: "18:00" }],
      tue: [{ open: "09:00", close: "18:00" }],
      wed: [{ open: "09:00", close: "18:00" }],
      thu: [{ open: "09:00", close: "18:00" }],
      fri: [{ open: "09:00", close: "18:00" }],
    });
    expect(toPayload({ ...base, ads_account_id: "", hours_weekdays: "" }, null).profile).toMatchObject({ ads_account_id: null, business_hours: {} });
  });
  it("validates obvious mistakes before hitting the backend", () => {
    expect(clientFormSchema.safeParse({ ...base, name: " " }).success).toBe(false);
    expect(clientFormSchema.safeParse({ ...base, ga4_property_id: "12" }).success).toBe(false);
    expect(clientFormSchema.safeParse({ ...base, website: "not a url" }).success).toBe(false);
    expect(clientFormSchema.safeParse({ ...base, hours_weekdays: "18:00-09:00" }).success).toBe(false);
    expect(clientFormSchema.safeParse({ ...base, gtm_container_id: "GTM-ABC1234", hours_sunday: "10:00 - 14:00" }).success).toBe(true);
  });
});
