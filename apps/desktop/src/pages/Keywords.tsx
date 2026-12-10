import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { ScopeActions, ScopeGate, ScopeMeta, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Input, Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { KeywordReport } from "@/lib/schemas";
import { searchKey } from "@/lib/text";

/** Rows rendered at once; the filter narrows the rest. */
export const KEYWORD_ROW_LIMIT = 500;

type Row = KeywordReport["keywords"][number];
export type KeywordFilter = { q: string; status: "" | "ENABLED" | "PAUSED"; wasteOnly: boolean };

/** Text (Turkish-insensitive, over keyword, campaign and ad group), status, and "spend without conversions". */
export function filterKeywords(rows: Row[], f: KeywordFilter): Row[] {
  const key = searchKey(f.q);
  return rows.filter(
    (r) =>
      (!key || searchKey(`${r.text ?? ""} ${r.campaign_name ?? ""} ${r.ad_group_name ?? ""}`).includes(key)) &&
      (!f.status || r.status === f.status) &&
      (!f.wasteOnly || (r.metrics.cost_micros > 0 && r.metrics.conversions === 0)),
  );
}

const statusTone: Record<string, "success" | "warning" | "neutral"> = { ENABLED: "success", PAUSED: "warning" };

function qsTone(qs: number | null): "success" | "warning" | "danger" | "neutral" {
  if (qs == null) return "neutral";
  return qs >= 7 ? "success" : qs >= 5 ? "warning" : "danger";
}

export function KeywordsPage() {
  const { t } = useTranslation();
  const scope = useReportScope();
  const { selected, from, to } = scope;
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<KeywordFilter["status"]>("");
  const [wasteOnly, setWasteOnly] = useState(false);
  const deferredQ = useDeferredValue(q);

  const report = useQuery({
    queryKey: qk.keywordReport(selected?.id ?? "", from, to),
    queryFn: () => api.keywordReport(selected?.id ?? "", from, to),
    enabled: Boolean(selected),
  });
  const r = report.data;
  const { money, num, pct } = useFormatters(r?.currency_code ?? null);
  const rows = useMemo(() => filterKeywords(r?.keywords ?? [], { q: deferredQ, status, wasteOnly }), [r, deferredQ, status, wasteOnly]);

  if (!scope.ready) return <ScopeGate scope={scope} title={t("keywords.title")} subtitle={t("keywords.subtitle")} />;

  return (
    <>
      <PageHeader title={t("keywords.title")} subtitle={scopeSubtitle(scope, t("keywords.subtitle"))} actions={<ScopeActions scope={scope} />} />
      <div className="grid gap-4 px-6 pb-8">
        <ScopeMeta scope={scope} coverage={r} />

        {report.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : (
          <Panel
            title={t("keywords.tableTitle")}
            actions={r ? <Badge>{rows.length === r.keywords.length ? r.keywords.length : t("keywords.filtered", { shown: rows.length, total: r.keywords.length })}</Badge> : null}
          >
            <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2">
              <div className="relative w-72">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-fg-faint" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("keywords.searchPlaceholder")} className="pl-8" aria-label={t("common.search")} maxLength={100} />
              </div>
              <Select aria-label={t("keywords.col.status")} value={status} onChange={(e) => setStatus(e.target.value as KeywordFilter["status"])} className="w-40">
                <option value="">{t("keywords.allStatuses")}</option>
                <option value="ENABLED">{t("campaigns.status.ENABLED")}</option>
                <option value="PAUSED">{t("campaigns.status.PAUSED")}</option>
              </Select>
              <label className="flex items-center gap-1.5 text-xs text-fg-muted">
                <input type="checkbox" checked={wasteOnly} onChange={(e) => setWasteOnly(e.target.checked)} />
                {t("keywords.wasteOnly")}
              </label>
            </div>
            {report.isLoading ? (
              <div className="p-4">
                <Skeleton className="h-8 w-full" />
              </div>
            ) : !r?.keywords.length ? (
              <EmptyState title={t("keywords.empty")} body={t("keywords.emptyBody")} />
            ) : !rows.length ? (
              <EmptyState title={t("keywords.noMatch")} />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-left text-2xs text-fg-faint uppercase">
                    <tr className="border-b border-border">
                      <th className="px-4 py-2 font-medium">{t("keywords.col.keyword")}</th>
                      <th className="px-3 py-2 font-medium">{t("keywords.col.match")}</th>
                      <th className="px-3 py-2 font-medium">{t("keywords.col.status")}</th>
                      <th className="px-3 py-2 text-right font-medium" title={t("keywords.qsHint")}>
                        {t("keywords.col.qs")}
                      </th>
                      <th className="px-3 py-2 font-medium">{t("keywords.col.adGroup")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.cost")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.impressions")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.clicks")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.ctr")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.avgCpc")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.conversions")}</th>
                      <th className="px-4 py-2 text-right font-medium">{t("overview.metrics.costPerConv")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rows.slice(0, KEYWORD_ROW_LIMIT).map((k) => (
                      <tr key={`${k.ad_group_id}~${k.criterion_id}`}>
                        <td className="px-4 py-2 font-medium">{k.text ?? t("keywords.removed", { id: k.criterion_id })}</td>
                        <td className="px-3 py-2 text-fg-muted">{k.match_type ? t(`keywords.match.${k.match_type}`, { defaultValue: k.match_type }) : "—"}</td>
                        <td className="px-3 py-2">
                          {k.status ? <Badge tone={statusTone[k.status] ?? "neutral"}>{t(`campaigns.status.${k.status}`, { defaultValue: k.status })}</Badge> : "—"}
                        </td>
                        <td className="px-3 py-2 text-right">{k.quality_score == null ? "—" : <Badge tone={qsTone(k.quality_score)}>{k.quality_score}</Badge>}</td>
                        <td className="max-w-64 truncate px-3 py-2 text-fg-muted" title={`${k.campaign_name ?? ""} › ${k.ad_group_name ?? ""}`}>
                          {k.campaign_name ?? "—"} › {k.ad_group_name ?? "—"}
                        </td>
                        <td className="px-3 py-2 text-right">{money(k.metrics.cost_micros)}</td>
                        <td className="px-3 py-2 text-right">{num(k.metrics.impressions)}</td>
                        <td className="px-3 py-2 text-right">{num(k.metrics.clicks)}</td>
                        <td className="px-3 py-2 text-right">{pct(k.metrics.ctr)}</td>
                        <td className="px-3 py-2 text-right">{money(k.metrics.average_cpc_micros)}</td>
                        <td className="px-3 py-2 text-right">{num(k.metrics.conversions, 2)}</td>
                        <td className="px-4 py-2 text-right">{money(k.metrics.cost_per_conversion_micros)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {rows.length > KEYWORD_ROW_LIMIT ? (
                  <p className="border-t border-border px-4 py-2 text-2xs text-fg-faint">{t("keywords.truncated", { n: KEYWORD_ROW_LIMIT, total: rows.length })}</p>
                ) : null}
              </div>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}
