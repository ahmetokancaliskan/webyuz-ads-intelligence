import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { ScopeActions, ScopeGate, ScopeMeta, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import { formatMicros } from "@/lib/utils";

const statusTone: Record<string, "success" | "warning" | "neutral"> = { ENABLED: "success", HIDDEN: "neutral" };

/** Conversion action settings as last synced. A snapshot: there is no date range. */
export function ConversionsPage() {
  const { t } = useTranslation();
  const scope = useReportScope();
  const { selected } = scope;
  const { locale } = useFormatters(null);

  const report = useQuery({
    queryKey: qk.conversionActions(selected?.id ?? ""),
    queryFn: () => api.conversionActions(selected?.id ?? ""),
    enabled: Boolean(selected),
  });
  const r = report.data;
  const yesNo = (v: boolean | null) => (v == null ? "—" : v ? t("conversions.yes") : t("conversions.no"));

  if (!scope.ready) return <ScopeGate scope={scope} title={t("conversions.title")} subtitle={t("conversions.subtitle")} />;

  return (
    <>
      <PageHeader title={t("conversions.title")} subtitle={scopeSubtitle(scope, t("conversions.subtitle"))} actions={<ScopeActions scope={scope} showRange={false} />} />
      <div className="grid gap-4 px-6 pb-8">
        <ScopeMeta scope={scope} coverage={undefined} />

        {report.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : (
          <Panel title={t("conversions.tableTitle")} actions={r ? <Badge>{r.conversion_actions.length}</Badge> : null}>
            <p className="border-b border-border px-4 py-2 text-2xs text-fg-faint">{t("conversions.note")}</p>
            {report.isLoading ? (
              <div className="p-4">
                <Skeleton className="h-8 w-full" />
              </div>
            ) : !r?.conversion_actions.length ? (
              r?.last_synced_at ? (
                <EmptyState title={t("conversions.empty")} body={t("conversions.emptyBody")} />
              ) : (
                <EmptyState title={t("conversions.notSynced")} body={t("campaigns.noData")} />
              )
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-left text-2xs text-fg-faint uppercase">
                    <tr className="border-b border-border">
                      <th className="px-4 py-2 font-medium">{t("conversions.col.name")}</th>
                      <th className="px-3 py-2 font-medium">{t("conversions.col.status")}</th>
                      <th className="px-3 py-2 font-medium" title={t("conversions.primaryHint")}>
                        {t("conversions.col.goal")}
                      </th>
                      <th className="px-3 py-2 font-medium" title={t("conversions.includedHint")}>
                        {t("conversions.col.included")}
                      </th>
                      <th className="px-3 py-2 font-medium">{t("conversions.col.category")}</th>
                      <th className="px-3 py-2 font-medium">{t("conversions.col.source")}</th>
                      <th className="px-3 py-2 font-medium">{t("conversions.col.counting")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("conversions.col.value")}</th>
                      <th className="px-4 py-2 text-right font-medium">{t("conversions.col.lookback")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {r.conversion_actions.map((c) => (
                      <tr key={c.conversion_action_id}>
                        <td className="px-4 py-2 font-medium">{c.name}</td>
                        <td className="px-3 py-2">
                          <Badge tone={statusTone[c.status] ?? "warning"}>{t(`conversions.status.${c.status}`, { defaultValue: c.status })}</Badge>
                        </td>
                        <td className="px-3 py-2">
                          {c.primary_for_goal == null ? "—" : <Badge tone={c.primary_for_goal ? "success" : "neutral"}>{c.primary_for_goal ? t("conversions.primary") : t("conversions.secondary")}</Badge>}
                        </td>
                        <td className="px-3 py-2">{yesNo(c.include_in_conversions_metric)}</td>
                        <td className="px-3 py-2 text-fg-muted">{c.category ? t(`conversions.category.${c.category}`, { defaultValue: c.category }) : "—"}</td>
                        <td className="px-3 py-2 text-fg-muted">{c.origin ? t(`conversions.origin.${c.origin}`, { defaultValue: c.origin }) : (c.type ?? "—")}</td>
                        <td className="px-3 py-2 text-fg-muted">{c.counting_type ? t(`conversions.counting.${c.counting_type}`, { defaultValue: c.counting_type }) : "—"}</td>
                        <td className="px-3 py-2 text-right">
                          {c.default_value_micros == null ? "—" : formatMicros(c.default_value_micros, c.default_currency_code, locale)}
                          {c.always_use_default_value ? <div className="text-2xs text-fg-faint">{t("conversions.alwaysDefault")}</div> : null}
                        </td>
                        <td className="px-4 py-2 text-right">
                          {c.click_through_lookback_days == null ? "—" : t("conversions.days", { n: c.click_through_lookback_days })}
                          {c.view_through_lookback_days != null ? (
                            <div className="text-2xs text-fg-faint">{t("conversions.viewThrough", { n: c.view_through_lookback_days })}</div>
                          ) : null}
                        </td>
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
