import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { useTranslation } from "react-i18next";

import { ScopeActions, ScopeGate, ScopeMeta, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Input } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";

/** Rows requested from the backend (it sorts by cost first, so these are the costliest terms). */
export const SEARCH_TERM_LIMIT = 500;

const statusTone: Record<string, "success" | "danger" | "neutral"> = { ADDED: "success", EXCLUDED: "danger", ADDED_EXCLUDED: "danger" };

export function SearchTermsPage() {
  const { t } = useTranslation();
  const scope = useReportScope();
  const { selected, from, to } = scope;
  const [q, setQ] = useState("");
  const deferredQ = useDeferredValue(q.trim());

  // Filtering runs on the backend (Turkish-insensitive), over every synced term, not only the rows shown.
  const report = useQuery({
    queryKey: qk.searchTermReport(selected?.id ?? "", from, to, deferredQ, SEARCH_TERM_LIMIT),
    queryFn: () => api.searchTermReport(selected?.id ?? "", from, to, deferredQ, SEARCH_TERM_LIMIT),
    enabled: Boolean(selected),
    placeholderData: (prev) => prev,
  });
  const r = report.data;
  const { money, num, pct } = useFormatters(r?.currency_code ?? null);

  if (!scope.ready) return <ScopeGate scope={scope} title={t("searchTerms.title")} subtitle={t("searchTerms.subtitle")} />;

  return (
    <>
      <PageHeader title={t("searchTerms.title")} subtitle={scopeSubtitle(scope, t("searchTerms.subtitle"))} actions={<ScopeActions scope={scope} />} />
      <div className="grid gap-4 px-6 pb-8">
        <ScopeMeta scope={scope} coverage={r} />

        {report.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : (
          <Panel title={t("searchTerms.tableTitle")} actions={r ? <Badge>{r.total}</Badge> : null}>
            <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2">
              <div className="relative w-72">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-fg-faint" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("searchTerms.searchPlaceholder")} className="pl-8" aria-label={t("common.search")} maxLength={200} />
              </div>
              <span className="text-2xs text-fg-faint">{t("searchTerms.sortNote")}</span>
            </div>
            {report.isLoading ? (
              <div className="p-4">
                <Skeleton className="h-8 w-full" />
              </div>
            ) : !r?.search_terms.length ? (
              deferredQ ? <EmptyState title={t("searchTerms.noMatch")} /> : <EmptyState title={t("searchTerms.empty")} body={t("searchTerms.emptyBody")} />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-left text-2xs text-fg-faint uppercase">
                    <tr className="border-b border-border">
                      <th className="px-4 py-2 font-medium">{t("searchTerms.col.term")}</th>
                      <th className="px-3 py-2 font-medium" title={t("searchTerms.statusHint")}>
                        {t("searchTerms.col.status")}
                      </th>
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
                    {r.search_terms.map((s) => (
                      <tr key={`${s.campaign_id}~${s.ad_group_id}~${s.search_term}`}>
                        <td className="px-4 py-2 font-medium">{s.search_term}</td>
                        <td className="px-3 py-2">
                          {s.status ? <Badge tone={statusTone[s.status] ?? "neutral"}>{t(`searchTerms.status.${s.status}`, { defaultValue: s.status })}</Badge> : "—"}
                        </td>
                        <td className="max-w-64 truncate px-3 py-2 text-fg-muted" title={`${s.campaign_name ?? ""} › ${s.ad_group_name ?? ""}`}>
                          {s.campaign_name ?? "—"} › {s.ad_group_name ?? "—"}
                        </td>
                        <td className="px-3 py-2 text-right">{money(s.metrics.cost_micros)}</td>
                        <td className="px-3 py-2 text-right">{num(s.metrics.impressions)}</td>
                        <td className="px-3 py-2 text-right">{num(s.metrics.clicks)}</td>
                        <td className="px-3 py-2 text-right">{pct(s.metrics.ctr)}</td>
                        <td className="px-3 py-2 text-right">{num(s.metrics.conversions, 2)}</td>
                        <td className="px-4 py-2 text-right">{money(s.metrics.cost_per_conversion_micros)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {r.total > r.search_terms.length ? (
                  <p className="border-t border-border px-4 py-2 text-2xs text-fg-faint">{t("searchTerms.truncated", { n: r.search_terms.length, total: r.total })}</p>
                ) : null}
              </div>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}
