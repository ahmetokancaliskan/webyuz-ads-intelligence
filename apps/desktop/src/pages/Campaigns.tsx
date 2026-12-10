import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { ScopeActions, ScopeGate, ScopeMeta, delta, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { Metrics } from "@/lib/schemas";

export { delta, isoDaysAgo } from "@/components/reports/ReportScope";

const statusTone: Record<string, "success" | "warning" | "neutral"> = { ENABLED: "success", PAUSED: "warning" };

export function CampaignsPage() {
  const { t } = useTranslation();
  const scope = useReportScope();
  const { selected, from, to } = scope;

  const report = useQuery({
    queryKey: qk.campaignReport(selected?.id ?? "", from, to),
    queryFn: () => api.campaignReport(selected?.id ?? "", from, to),
    enabled: Boolean(selected),
  });

  const r = report.data;
  const { locale, money, num, pct } = useFormatters(r?.currency_code ?? null);

  if (!scope.ready) return <ScopeGate scope={scope} title={t("campaigns.title")} subtitle={t("campaigns.subtitle")} />;

  const kpis: [string, (m: Metrics) => number | null, (v: number | null) => string, boolean][] = [
    [t("overview.metrics.cost"), (m) => m.cost_micros, money, false],
    [t("overview.metrics.impressions"), (m) => m.impressions, (v) => num(v), true],
    [t("overview.metrics.clicks"), (m) => m.clicks, (v) => num(v), true],
    [t("overview.metrics.ctr"), (m) => m.ctr, pct, true],
    [t("overview.metrics.avgCpc"), (m) => m.average_cpc_micros, money, false],
    [t("overview.metrics.conversions"), (m) => m.conversions, (v) => num(v, 2), true],
    [t("overview.metrics.costPerConv"), (m) => m.cost_per_conversion_micros, money, false],
    [t("overview.metrics.roas"), (m) => m.roas, (v) => num(v, 2), true],
  ];

  return (
    <>
      <PageHeader title={t("campaigns.title")} subtitle={scopeSubtitle(scope, t("campaigns.subtitle"))} actions={<ScopeActions scope={scope} />} />
      <div className="grid gap-4 px-6 pb-8">
        <ScopeMeta scope={scope} coverage={r} />

        {report.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : (
          <>
            <Panel title={t("campaigns.kpiTitle")} actions={r ? <Badge>{t("campaigns.vsPrevious", { from: r.previous_from, to: r.previous_to })}</Badge> : null}>
              <div className="grid grid-cols-4 divide-x divide-y divide-border xl:grid-cols-8 xl:divide-y-0">
                {kpis.map(([label, pick, fmt, upIsGood]) => {
                  const v = r ? pick(r.totals) : null;
                  const d = r ? delta(v, pick(r.previous_totals)) : null;
                  const good = d == null ? null : upIsGood ? d >= 0 : d <= 0;
                  return (
                    <div key={label} className="px-4 py-3">
                      <div className="text-2xs text-fg-faint">{label}</div>
                      <div className="mt-1 text-sm font-semibold tabular-nums">{report.isLoading ? <Skeleton className="h-4 w-16" /> : fmt(v)}</div>
                      <div className={`mt-0.5 text-2xs tabular-nums ${good == null ? "text-fg-faint" : good ? "text-success" : "text-danger"}`}>
                        {d == null ? "—" : `${d >= 0 ? "+" : ""}${(d * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %`}
                      </div>
                    </div>
                  );
                })}
              </div>
            </Panel>

            <Panel title={t("campaigns.tableTitle")} actions={r ? <Badge>{r.campaigns.length}</Badge> : null}>
              {report.isLoading ? (
                <div className="p-4">
                  <Skeleton className="h-8 w-full" />
                </div>
              ) : !r?.campaigns.length ? (
                <EmptyState title={t("campaigns.noCampaigns")} body={t("campaigns.noCampaignsBody")} />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="text-left text-2xs text-fg-faint uppercase">
                      <tr className="border-b border-border">
                        <th className="px-4 py-2 font-medium">{t("campaigns.col.name")}</th>
                        <th className="px-3 py-2 font-medium">{t("campaigns.col.status")}</th>
                        <th className="px-3 py-2 font-medium">{t("campaigns.col.type")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("campaigns.col.budget")}</th>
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
                      {r.campaigns.map((c) => (
                        <tr key={c.campaign_id}>
                          <td className="px-4 py-2 font-medium">{c.name ?? t("campaigns.unknownCampaign", { id: c.campaign_id })}</td>
                          <td className="px-3 py-2">
                            {c.status ? <Badge tone={statusTone[c.status] ?? "neutral"}>{t(`campaigns.status.${c.status}`, { defaultValue: c.status })}</Badge> : "—"}
                          </td>
                          <td className="px-3 py-2 text-fg-muted">{c.channel_type ? t(`campaigns.channel.${c.channel_type}`, { defaultValue: c.channel_type }) : "—"}</td>
                          <td className="px-3 py-2 text-right">{money(c.budget_amount_micros)}</td>
                          <td className="px-3 py-2 text-right">{money(c.metrics.cost_micros)}</td>
                          <td className="px-3 py-2 text-right">{num(c.metrics.impressions)}</td>
                          <td className="px-3 py-2 text-right">{num(c.metrics.clicks)}</td>
                          <td className="px-3 py-2 text-right">{pct(c.metrics.ctr)}</td>
                          <td className="px-3 py-2 text-right">{money(c.metrics.average_cpc_micros)}</td>
                          <td className="px-3 py-2 text-right">{num(c.metrics.conversions, 2)}</td>
                          <td className="px-4 py-2 text-right">{money(c.metrics.cost_per_conversion_micros)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </>
        )}
      </div>
    </>
  );
}
