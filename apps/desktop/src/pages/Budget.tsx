import { useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { BudgetOverview } from "@/lib/schemas";
import { formatCustomerId, formatMicros } from "@/lib/utils";

type Row = BudgetOverview["accounts"][number];

/** over: projected above budget by 10 %+, under: below 80 %, null: no budget or no projection. */
export function pacingState(pacing: number | null): "over" | "under" | "ok" | null {
  if (pacing == null) return null;
  return pacing > 1.1 ? "over" : pacing < 0.8 ? "under" : "ok";
}
const tone = { over: "danger", under: "warning", ok: "success" } as const;

export function BudgetPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const q = useQuery({ queryKey: qk.budget, queryFn: api.budgetOverview });
  const money = (v: number | null, c: string | null) => formatMicros(v, c, locale);
  const pct = (v: number | null) => (v == null ? "—" : (v * 100).toLocaleString(locale, { maximumFractionDigits: 0 }) + " %");

  return (
    <>
      <PageHeader title={t("budgetPage.title")} subtitle={t("budgetPage.subtitle")} />
      <div className="grid gap-4 px-6 pb-8">
        {q.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : q.isError || !q.data ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : !q.data.accounts.length ? (
          <Panel>
            <EmptyState
              title={t("budgetPage.empty")}
              body={t("budgetPage.emptyBody")}
              action={
                <Button asChild size="sm" variant="primary">
                  <Link to="/campaigns">{t("budgetPage.goSync")}</Link>
                </Button>
              }
            />
          </Panel>
        ) : (
          <>
            <Panel title={t("budgetPage.pacingTitle")}>
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-left text-2xs text-fg-faint uppercase">
                    <tr className="border-b border-border">
                      <th className="px-4 py-2 font-medium">{t("budgetPage.col.account")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("budgetPage.col.mtd")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("budgetPage.col.projected")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("budgetPage.col.monthly")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("budgetPage.col.pacing")}</th>
                      <th className="px-4 py-2 text-right font-medium">{t("budgetPage.col.daily")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {q.data.accounts.map((r: Row) => {
                      const st = pacingState(r.pacing);
                      return (
                        <tr key={r.account_id} data-testid="budget-row">
                          <td className="px-4 py-2">
                            <div className="font-medium">{r.account_name ?? formatCustomerId(r.customer_id)}</div>
                            <div className="text-2xs text-fg-faint">
                              {formatCustomerId(r.customer_id)}
                              {r.client_name ? ` · ${r.client_name}` : ""} · {t("budgetPage.dayOf", { d: r.elapsed_days, n: r.days_in_month })}
                            </div>
                          </td>
                          <td className="px-3 py-2 text-right">
                            {r.month_covered ? money(r.mtd_cost_micros, r.currency_code) : <span className="text-fg-faint" title={t("budgetPage.notCoveredHint")}>{t("budgetPage.notCovered")}</span>}
                          </td>
                          <td className="px-3 py-2 text-right">
                            {r.projected_micros != null ? money(r.projected_micros, r.currency_code) : <span className="text-fg-faint">{t("budgetPage.noProjection")}</span>}
                          </td>
                          <td className="px-3 py-2 text-right">
                            {r.budget_currency_mismatch ? (
                              <span className="text-warning" title={t("budgetPage.mismatchHint")}>
                                {t("budgetPage.mismatch")}
                              </span>
                            ) : r.monthly_budget_micros != null ? (
                              money(r.monthly_budget_micros, r.currency_code)
                            ) : (
                              <span className="text-fg-faint">{t("budgetPage.noBudget")}</span>
                            )}
                          </td>
                          <td className="px-3 py-2 text-right">{st ? <Badge tone={tone[st]}>{`${pct(r.pacing)} · ${t(`budgetPage.state.${st}`)}`}</Badge> : "—"}</td>
                          <td className="px-4 py-2 text-right">{money(r.daily_budget_micros, r.currency_code)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="border-t border-border px-4 py-2 text-2xs text-fg-faint">{t("budgetPage.note")}</p>
            </Panel>

            <Panel title={t("budgetPage.limitedTitle")}>
              {q.data.accounts.every((r) => !r.limited_campaigns.length) ? (
                <EmptyState title={t("budgetPage.noLimited")} body={t("budgetPage.noLimitedBody")} />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="text-left text-2xs text-fg-faint uppercase">
                      <tr className="border-b border-border">
                        <th className="px-4 py-2 font-medium">{t("budgetPage.col.campaign")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("budgetPage.col.daily")}</th>
                        <th className="px-3 py-2 text-right font-medium">{t("budgetPage.col.share")}</th>
                        <th className="px-4 py-2 text-right font-medium">{t("budgetPage.col.lost")}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {q.data.accounts.flatMap((r) =>
                        r.limited_campaigns.map((c) => (
                          <tr key={`${r.account_id}~${c.campaign_id}`}>
                            <td className="px-4 py-2">
                              <div className="font-medium">{c.name}</div>
                              <div className="text-2xs text-fg-faint">{r.account_name ?? formatCustomerId(r.customer_id)}</div>
                            </td>
                            <td className="px-3 py-2 text-right">{money(c.budget_micros, r.currency_code)}</td>
                            <td className="px-3 py-2 text-right">{pct(c.impression_share)}</td>
                            <td className="px-4 py-2 text-right text-warning">{pct(c.budget_lost)}</td>
                          </tr>
                        )),
                      )}
                    </tbody>
                  </table>
                  <p className="flex items-center gap-1.5 border-t border-border px-4 py-2 text-2xs text-fg-faint">
                    <AlertTriangle className="size-3" /> {t("budgetPage.limitedNote")}
                  </p>
                </div>
              )}
            </Panel>
          </>
        )}
      </div>
    </>
  );
}
