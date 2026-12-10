import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { ScopeActions, ScopeGate, ScopeMeta, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Input, Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { AdReport } from "@/lib/schemas";
import { searchKey } from "@/lib/text";

type Row = AdReport["ads"][number];
export type AdFilter = { q: string; policy: "" | "limited" };

/** Approval states that mean the ad is not serving fully. */
const LIMITED = new Set(["APPROVED_LIMITED", "AREA_OF_INTEREST_ONLY", "DISAPPROVED"]);

export function filterAds(rows: Row[], f: AdFilter): Row[] {
  const key = searchKey(f.q);
  return rows.filter(
    (r) =>
      (!key || searchKey([...r.headlines, ...r.descriptions, ...r.final_urls, r.campaign_name ?? "", r.ad_group_name ?? ""].join(" ")).includes(key)) &&
      (!f.policy || (r.approval_status != null && LIMITED.has(r.approval_status))),
  );
}

const statusTone: Record<string, "success" | "warning" | "neutral"> = { ENABLED: "success", PAUSED: "warning" };
const approvalTone: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  APPROVED: "success",
  APPROVED_LIMITED: "warning",
  AREA_OF_INTEREST_ONLY: "warning",
  DISAPPROVED: "danger",
};
const strengthTone: Record<string, "success" | "warning" | "danger" | "neutral"> = { EXCELLENT: "success", GOOD: "success", AVERAGE: "warning", POOR: "danger" };

function host(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

export function AdsPage() {
  const { t } = useTranslation();
  const scope = useReportScope();
  const { selected, from, to } = scope;
  const [q, setQ] = useState("");
  const [policy, setPolicy] = useState<AdFilter["policy"]>("");
  const deferredQ = useDeferredValue(q);

  const report = useQuery({
    queryKey: qk.adReport(selected?.id ?? "", from, to),
    queryFn: () => api.adReport(selected?.id ?? "", from, to),
    enabled: Boolean(selected),
  });
  const r = report.data;
  const { money, num, pct } = useFormatters(r?.currency_code ?? null);
  const rows = useMemo(() => filterAds(r?.ads ?? [], { q: deferredQ, policy }), [r, deferredQ, policy]);

  if (!scope.ready) return <ScopeGate scope={scope} title={t("ads.title")} subtitle={t("ads.subtitle")} />;

  return (
    <>
      <PageHeader title={t("ads.title")} subtitle={scopeSubtitle(scope, t("ads.subtitle"))} actions={<ScopeActions scope={scope} />} />
      <div className="grid gap-4 px-6 pb-8">
        <ScopeMeta scope={scope} coverage={r} />

        {report.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : (
          <Panel
            title={t("ads.tableTitle")}
            actions={r ? <Badge>{rows.length === r.ads.length ? r.ads.length : t("keywords.filtered", { shown: rows.length, total: r.ads.length })}</Badge> : null}
          >
            <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2">
              <div className="relative w-72">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-fg-faint" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("ads.searchPlaceholder")} className="pl-8" aria-label={t("common.search")} maxLength={100} />
              </div>
              <Select aria-label={t("ads.col.approval")} value={policy} onChange={(e) => setPolicy(e.target.value as AdFilter["policy"])} className="w-56">
                <option value="">{t("ads.allApprovals")}</option>
                <option value="limited">{t("ads.limitedOnly")}</option>
              </Select>
            </div>
            {report.isLoading ? (
              <div className="p-4">
                <Skeleton className="h-8 w-full" />
              </div>
            ) : !r?.ads.length ? (
              <EmptyState title={t("ads.empty")} body={t("ads.emptyBody")} />
            ) : !rows.length ? (
              <EmptyState title={t("ads.noMatch")} />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-left text-2xs text-fg-faint uppercase">
                    <tr className="border-b border-border">
                      <th className="px-4 py-2 font-medium">{t("ads.col.ad")}</th>
                      <th className="px-3 py-2 font-medium">{t("ads.col.status")}</th>
                      <th className="px-3 py-2 font-medium">{t("ads.col.approval")}</th>
                      <th className="px-3 py-2 font-medium">{t("ads.col.strength")}</th>
                      <th className="px-3 py-2 font-medium">{t("keywords.col.adGroup")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.cost")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.impressions")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.clicks")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.ctr")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.conversions")}</th>
                      <th className="px-4 py-2 text-right font-medium">{t("overview.metrics.costPerConv")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rows.map((a) => (
                      <tr key={`${a.ad_group_id}~${a.ad_id}`} className="align-top">
                        <td className="max-w-96 px-4 py-2">
                          {a.headlines.length ? (
                            <div className="font-medium">{a.headlines.slice(0, 3).join(" | ")}</div>
                          ) : (
                            <div className="font-medium">
                              {a.status == null
                                ? t("ads.removed", { id: a.ad_id })
                                : t(`ads.type.${a.type ?? "UNKNOWN"}`, { defaultValue: a.type ?? t("ads.unknownType") })}
                            </div>
                          )}
                          {a.descriptions[0] ? <div className="truncate text-fg-muted">{a.descriptions[0]}</div> : null}
                          {a.final_urls[0] ? (
                            <div className="text-2xs text-fg-faint">
                              {host(a.final_urls[0])}
                              {a.path1 ? `/${a.path1}` : ""}
                              {a.path2 ? `/${a.path2}` : ""}
                            </div>
                          ) : null}
                          {a.headlines.length ? <div className="text-2xs text-fg-faint">{t("ads.assetCount", { h: a.headlines.length, d: a.descriptions.length })}</div> : null}
                        </td>
                        <td className="px-3 py-2">
                          {a.status ? <Badge tone={statusTone[a.status] ?? "neutral"}>{t(`campaigns.status.${a.status}`, { defaultValue: a.status })}</Badge> : "—"}
                        </td>
                        <td className="px-3 py-2" title={a.policy_topics.join(", ")}>
                          {a.approval_status ? (
                            <Badge tone={approvalTone[a.approval_status] ?? "neutral"}>{t(`ads.approval.${a.approval_status}`, { defaultValue: a.approval_status })}</Badge>
                          ) : (
                            "—"
                          )}
                          {a.policy_topics.length ? <div className="mt-0.5 text-2xs text-fg-faint">{a.policy_topics.join(", ")}</div> : null}
                        </td>
                        <td className="px-3 py-2">
                          {a.ad_strength && a.ad_strength !== "UNSPECIFIED" && a.ad_strength !== "UNKNOWN" ? (
                            <Badge tone={strengthTone[a.ad_strength] ?? "neutral"}>{t(`ads.strength.${a.ad_strength}`, { defaultValue: a.ad_strength })}</Badge>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="max-w-56 truncate px-3 py-2 text-fg-muted" title={`${a.campaign_name ?? ""} › ${a.ad_group_name ?? ""}`}>
                          {a.campaign_name ?? "—"} › {a.ad_group_name ?? "—"}
                        </td>
                        <td className="px-3 py-2 text-right">{money(a.metrics.cost_micros)}</td>
                        <td className="px-3 py-2 text-right">{num(a.metrics.impressions)}</td>
                        <td className="px-3 py-2 text-right">{num(a.metrics.clicks)}</td>
                        <td className="px-3 py-2 text-right">{pct(a.metrics.ctr)}</td>
                        <td className="px-3 py-2 text-right">{num(a.metrics.conversions, 2)}</td>
                        <td className="px-4 py-2 text-right">{money(a.metrics.cost_per_conversion_micros)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}
