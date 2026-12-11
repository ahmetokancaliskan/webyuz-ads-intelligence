import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import i18n from "i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Change } from "@/lib/schemas";

import { allowedSteps, ChangeRow, changeErrorText, isProposable } from "./History";

const NOW = new Date("2026-12-11T10:00:00Z");
const change = (over: Partial<Change> = {}): Change => ({
  id: "c1",
  ads_account_id: "a1",
  action: "add_campaign_negative",
  target: { campaign_id: "11" },
  params: { text: "diş hekimi iş ilanı", match_type: "EXACT" },
  label: "diş hekimi iş ilanı · Diş Implant Arama",
  risk: "low",
  origin: "user",
  status: "draft",
  finding_fingerprint: "ST-001|search_term|x",
  revert_of_id: null,
  before: null,
  after: null,
  error_code: null,
  created_at: "2026-12-11T09:50:00Z",
  validated_at: null,
  approved_at: null,
  applied_at: null,
  reverted_at: null,
  validation_expires_at: null,
  events: [{ event: "created", occurred_at: "2026-12-11T09:50:00Z", operations: 0, details: {} }],
  ...over,
});

describe("change history", () => {
  afterEach(cleanup);

  it("tags changes made by the autopilot", () => {
    render(<ChangeRow c={change({ origin: "autopilot", status: "applied" })} assistantMode busy={false} onStep={() => undefined} now={NOW} />);
    expect(screen.getByText("Otopilot")).toBeInTheDocument();
  });

  it("only offers apply in Assistant mode with a fresh pre-check", () => {
    const validated = change({ status: "validated", validated_at: "2026-12-11T09:55:00Z", validation_expires_at: "2026-12-11T10:10:00Z" });
    expect(allowedSteps(change(), true, NOW).steps).toEqual(["validate", "reject"]);
    expect(allowedSteps(validated, false, NOW).steps).toEqual(["validate", "reject"]);
    expect(allowedSteps(validated, true, NOW).steps).toEqual(["apply", "validate", "reject"]);
    const old = { ...validated, validation_expires_at: "2026-12-11T09:59:00Z" };
    expect(allowedSteps(old, true, NOW)).toEqual({ steps: ["validate", "reject"], expired: true });
    expect(allowedSteps(change({ status: "applied" }), false, NOW).steps).toEqual(["revert"]);
    for (const s of ["failed", "rejected", "reverted", "interrupted", "applying"] as const) expect(allowedSteps(change({ status: s }), true, NOW).steps).toEqual([]);
  });

  it("explains backend error codes in Turkish", () => {
    const t = i18n.t.bind(i18n);
    expect(changeErrorText("precondition:STATE_CHANGED", t)).toBe("Ön doğrulamadan sonra Google Ads'te durum değişti; uygulanmadı.");
    expect(changeErrorText("converting_term_protected", t)).toMatch(/dönüşüm getiren/);
    expect(changeErrorText("policy_finding_error:X", t)).toBe("policy_finding_error:X");
  });

  it("renders a draft with its steps and no apply button", () => {
    const onStep = vi.fn();
    render(<ChangeRow c={change()} assistantMode={false} busy={false} onStep={onStep} now={NOW} />);
    expect(screen.getByText("Kampanyaya negatif anahtar kelime ekle")).toBeInTheDocument();
    expect(screen.getByText(/tam eşleme/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Onayla ve uygula/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Ön doğrula/ }));
    expect(onStep).toHaveBeenCalledWith("validate");
  });

  it("shows before/after and the outcome-unknown warning", () => {
    const { container } = render(
      <ChangeRow
        c={change({ status: "interrupted", error_code: "outcome_unknown", before: { campaign_status: "ENABLED", negative_exists: false } })}
        assistantMode
        busy={false}
        onStep={() => undefined}
        now={NOW}
      />,
    );
    expect(container.textContent).toMatch(/Önceki durum: ENABLED · Hayır/);
    expect(screen.getByText(/Otomatik tekrar denenmez/)).toBeInTheDocument();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("offers drafts only for findings with a safe action", () => {
    expect(isProposable({ rule_id: "ST-001", entity_type: "search_term", state: null })).toBe(true);
    expect(isProposable({ rule_id: "KW-001", entity_type: "keyword", state: "accepted" })).toBe(true);
    expect(isProposable({ rule_id: "ST-001", entity_type: "search_term", state: "rejected" })).toBe(false);
    expect(isProposable({ rule_id: "CNV-004", entity_type: "account", state: null })).toBe(false);
    expect(isProposable({ rule_id: "KW-002", entity_type: "keyword", state: null })).toBe(false);
  });
});
