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
  });
  it("validates obvious mistakes before hitting the backend", () => {
    expect(clientFormSchema.safeParse({ ...base, name: " " }).success).toBe(false);
    expect(clientFormSchema.safeParse({ ...base, ga4_property_id: "12" }).success).toBe(false);
    expect(clientFormSchema.safeParse({ ...base, website: "not a url" }).success).toBe(false);
  });
});
