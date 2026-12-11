import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Info } from "lucide-react";
import { useTranslation } from "react-i18next";

import { ScopeActions, ScopeGate, ScopeMeta, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { ClickQuality } from "@/lib/schemas";

type Signal = ClickQuality["signals"][number];

const severityTone: Record<Signal["severity"], "danger" | "warning" | "neutral"> = { high: "danger", medium: "warning", info: "neutral" };
const ipTone: Record<ClickQuality["campaigns"][number]["ip_exclusion"], "success" | "warning" | "neutral"> = { campaign: "success", account: "warning", unknown: "neutral" };

/** Rate change in percentage points, or null when either side has no clicks. */
export function rateDeltaPoints(cur: number | null, prev: number | null): number | null {
  return cur == null || prev == null ? null : (cur - prev) * 100;
}

export function ClickFraudPage() {
  const { t } = useTranslation();
  const scope = useReportScope();
  const { selected, from, to } = scope;

  const report = useQuery({
    queryKey: qk.clickQuality(selected?.id ?? "", from, to),
    queryFn: () => api.clickQuality(selected?.id ?? "", from, to),
    enabled: Boolean(selected),
  });
  const r = report.data;
  const { locale, num, pct } = useFormatters(null);

  if (!scope.ready) return <ScopeGate scope={scope} title={t("clickQuality.title")} subtitle={t("clickQuality.subtitle")} />;

  const campaignName = (id: string | null) => {
    if (!id) return "";
    const c = r?.campaigns.find((x) => x.campaign_id === id);
    return c?.name ?? t("campaigns.unknownCampaign", { id });
  };
  const signalText = (s: Signal) => {
    const v = s.values;
    const p = (k: string) => pct(typeof v[k] === "number" ? (v[k] as number) : null);
    const networks = [v.search_partners ? t("clickQuality.network.searchPartners") : null, v.display_network ? t("clickQuality.network.display") : null]
      .filter(Boolean)
      .join(", ");
    return t(`clickQuality.signal.${s.code}.body`, {
      rate: p("rate"),
      previous: p("previous_rate"),
      account: p("account_rate"),
      baseline: p("baseline"),
      invalid: num(typeof v.invalid === "number" ? v.invalid : null),
      total: num(typeof v.total === "number" ? v.total : null),
      campaign: campaignName(s.campaign_id),
      date: s.date ?? "",
      networks,
    });
  };
  const dp = rateDeltaPoints(r?.totals.rate ?? null, r?.previous_totals.rate ?? null);
  const activeDays = r?.days.filter((d) => d.clicks + d.invalid_clicks > 0) ?? [];

  return (
    <>
      <PageHeader title={t("clickQuality.title")} subtitle={scopeSubtitle(scope, t("clickQuality.subtitle"))} actions={<ScopeActions scope={scope} />} />
      <div className="grid gap-4 px-6 pb-8">
        <ScopeMeta scope={scope} coverage={r} />

        <div className="flex gap-2 rounded-md border border-border bg-surface px-3 py-2 text-xs text-fg-muted">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          <p>{t("clickQuality.honesty")}</p>
        </div>

        {r?.stream_status === "unavailable" ? (
          <div role="status" className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-xs">
            <AlertTriangle className="size-3.5 text-warning" />
            {t("clickQuality.unavailable", { code: r.stream_error ?? "?" })}
          </div>
        ) : null}

        {report.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : (
          <>
            <Panel title={t("campaigns.kpiTitle")} actions={r ? <Badge>{t("campaigns.vsPrevious", { from: r.previous_from, to: r.previous_to })}</Badge> : null}>
              <div className="grid grid-cols-2 divide-x divide-border xl:grid-cols-4">
                {[
                  [t("clickQuality.kpi.invalid"), num(r?.totals.invalid_clicks ?? null)],
                  [t("clickQuality.kpi.valid"), num(r?.totals.clicks ?? null)],
                  [t("clickQuality.kpi.rate"), pct(r?.totals.rate ?? null)],
                  [
                    t("clickQuality.kpi.previousRate"),
                    `${pct(r?.previous_totals.rate ?? null)}${dp == null ? "" : ` (${dp >= 0 ? "+" : ""}${dp.toLocaleString(locale, { maximumFractionDigits: 1 })} ${t("clickQuality.points")})`}`,
                  ],
                ].map(([label, value]) => (
                  <div key={label} className="px-4 py-3">
                    <div className="text-2xs text-fg-faint">{label}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums">{report.isLoading ? <Skeleton className="h-4 w-16" /> : value}</div>
                  </div>
                ))}
              </div>
            </Panel>

            <Panel title={t("clickQuality.signalsTitle")} actions={r ? <Badge>{r.signals.length}</Badge> : null}>
              {report.isLoading ? (
                <div className="p-4">
                  <Skeleton className="h-8 w-full" />
                </div>
              ) : !r?.signals.length ? (
                <EmptyState title={t("clickQuality.noSignals")} body={t("clickQuality.noSignalsBody")} />
              ) : (
                <ul className="divide-y divide-border">
                  {r.signals.map((s, i) => (
                    <li key={`${s.code}-${s.campaign_id ?? ""}-${s.date ?? ""}-${i}`} className="flex gap-3 px-4 py-2.5 text-xs">
                      <Badge tone={severityTone[s.severity]}>{t(`clickQuality.severity.${s.severity}`)}</Badge>
                      <div className="min-w-0">
                        <div className="font-medium">
                          <span className="mr-1.5 text-fg-faint tabular-nums">{s.code}</span>
                          {t(`clickQuality.signal.${s.code}.title`)}
                        </div>
                        <p className="mt-0.5 text-fg-muted">{signalText(s)}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>

            <Panel title={t("clickQuality.campaignsTitle")} actions={r ? <Badge>{r.campaigns.length}</Badge> : null}>
              {report.isLoading ? (
                <div className="p-4">
                  <Skeleton className="h-8 w-full" />
                </div>
              ) : !r?.campaigns.length ? (
                <EmptyState title={t("clickQuality.empty")} body={t("clickQuality.emptyBody")} />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="text-left text-2xs text-fg-faint uppercase">
                      <tr className="border-b border-border">
                        <th className="px-4 py-2 font-medium">{t("campaigns.col.name")}</th>
                        <th className="px-3 py-2 font-medium">{t("campaigns.col.type")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("clickQuality.kpi.valid")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("clickQuality.kpi.invalid")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("clickQuality.kpi.rate")}</th>
                        <th className="px-4 py-2 font-medium" title={t("clickQuality.ipHint")}>
                          {t("clickQuality.col.ip")}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {r.campaigns.map((c) => (
                        <tr key={c.campaign_id}>
                          <td className="px-4 py-2 font-medium">{c.name ?? t("campaigns.unknownCampaign", { id: c.campaign_id })}</td>
                          <td className="px-3 py-2 text-fg-muted">{c.channel_type ? t(`campaigns.channel.${c.channel_type}`, { defaultValue: c.channel_type }) : "—"}</td>
                          <td className="px-3 py-2 text-right">{num(c.clicks)}</td>
                          <td className="px-3 py-2 text-right">{num(c.invalid_clicks)}</td>
                          <td className="px-3 py-2 text-right">{pct(c.rate)}</td>
                          <td className="px-4 py-2">
                            <Badge tone={ipTone[c.ip_exclusion]}>{t(`clickQuality.ip.${c.ip_exclusion}`)}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            {activeDays.length ? (
              <Panel title={t("clickQuality.daysTitle")} actions={<Badge>{activeDays.length}</Badge>}>
                <div className="max-h-80 overflow-y-auto">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="sticky top-0 bg-surface text-left text-2xs text-fg-faint uppercase">
                      <tr className="border-b border-border">
                        <th className="px-4 py-2 font-medium">{t("clickQuality.col.date")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("clickQuality.kpi.valid")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("clickQuality.kpi.invalid")}</th>
                        <th className="px-4 py-2 text-right font-medium">{t("clickQuality.kpi.rate")}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {[...activeDays].reverse().map((d) => (
                        <tr key={d.date}>
                          <td className="px-4 py-1.5">{d.date}</td>
                          <td className="px-3 py-1.5 text-right">{num(d.clicks)}</td>
                          <td className="px-3 py-1.5 text-right">{num(d.invalid_clicks)}</td>
                          <td className="px-4 py-1.5 text-right">{pct(d.rate)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>
            ) : null}

            <Panel title={t("clickQuality.ipTitle")}>
              <div className="grid gap-1.5 px-4 py-3 text-xs text-fg-muted">
                <p>{t("clickQuality.ipBody")}</p>
                <p>{t("clickQuality.plannedBody")}</p>
              </div>
            </Panel>
          </>
        )}
      </div>
    </>
  );
}
