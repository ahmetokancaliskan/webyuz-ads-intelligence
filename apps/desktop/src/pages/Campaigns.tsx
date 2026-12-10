import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useAdsAccounts } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { Metrics } from "@/lib/schemas";
import { formatCustomerId, formatDateTime, formatMicros } from "@/lib/utils";

type Preset = "7" | "14" | "30";

/** Local calendar date (YYYY-MM-DD) n days before today. */
export function isoDaysAgo(n: number, now = new Date()): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - n);
  const p = (x: number) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** Relative change, or null when the previous value is 0 (a % change from 0 is meaningless). */
export function delta(cur: number | null, prev: number | null): number | null {
  if (cur == null || prev == null || prev === 0) return null;
  return (cur - prev) / prev;
}

const statusTone: Record<string, "success" | "warning" | "neutral"> = { ENABLED: "success", PAUSED: "warning" };

export function CampaignsPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const accounts = useAdsAccounts();
  const syncable = useMemo(() => (accounts.data ?? []).filter((a) => !a.is_manager && a.access.length > 0), [accounts.data]);
  const [accountId, setAccountId] = useState<string>("");
  const [preset, setPreset] = useState<Preset>("30");
  const selected = syncable.find((a) => a.id === accountId) ?? syncable[0];
  const from = isoDaysAgo(Number(preset) - 1);
  const to = isoDaysAgo(0);

  const report = useQuery({
    queryKey: qk.campaignReport(selected?.id ?? "", from, to),
    queryFn: () => api.campaignReport(selected?.id ?? "", from, to),
    enabled: Boolean(selected),
  });
  const usage = useQuery({ queryKey: qk.syncUsage, queryFn: api.syncUsage });
  const jobs = useQuery({
    queryKey: qk.syncJobs,
    queryFn: api.syncJobs,
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 1500 : false),
  });
  const openJob = jobs.data?.find((j) => j.ads_account_id === selected?.id && (j.status === "queued" || j.status === "running"));
  const lastJob = jobs.data?.find((j) => j.ads_account_id === selected?.id);

  // When a job for this account finishes, reload the report and tell the user how it went.
  const watching = useRef<string | null>(null);
  useEffect(() => {
    if (openJob) watching.current = openJob.id;
    else if (watching.current && lastJob?.id === watching.current) {
      watching.current = null;
      void qc.invalidateQueries({ queryKey: ["reports"] });
      void qc.invalidateQueries({ queryKey: qk.syncUsage });
      void qc.invalidateQueries({ queryKey: qk.adsAccounts });
      if (lastJob.status === "succeeded") toast(t("campaigns.syncDone"), "success");
      else toast(t("campaigns.syncFailed", { code: lastJob.error_code ?? "?" }), "danger");
    }
  }, [openJob, lastJob, qc, t]);

  const sync = useMutation({
    mutationFn: (ids?: string[]) => api.enqueueSync(ids),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: qk.syncJobs });
      if (r.queued === 0) toast(r.skipped_open ? t("campaigns.alreadyRunning") : t("campaigns.nothingToSync"), "warning");
      else if (r.queued > 1) toast(t("campaigns.queuedMany", { n: r.queued }), "neutral");
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.unknownError"), "danger"),
  });

  const r = report.data;
  const cur = r?.currency_code ?? null;
  const money = (v: number | null) => formatMicros(v, cur, locale);
  const num = (v: number | null, digits = 0) => (v == null ? "—" : v.toLocaleString(locale, { maximumFractionDigits: digits }));
  const pct = (v: number | null) => (v == null ? "—" : (v * 100).toLocaleString(locale, { maximumFractionDigits: 2 }) + " %");

  if (accounts.isLoading) {
    return (
      <>
        <PageHeader title={t("campaigns.title")} />
        <div className="px-6">
          <Skeleton className="h-24 w-full" />
        </div>
      </>
    );
  }
  if (!syncable.length) {
    return (
      <>
        <PageHeader title={t("campaigns.title")} subtitle={t("campaigns.subtitle")} />
        <div className="px-6">
          <Panel>
            <EmptyState
              title={t("campaigns.noAccounts")}
              body={t("campaigns.noAccountsBody")}
              action={
                <Button asChild size="sm" variant="primary">
                  <Link to="/google-accounts">{t("campaigns.goGoogle")}</Link>
                </Button>
              }
            />
          </Panel>
        </div>
      </>
    );
  }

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
      <PageHeader
        title={t("campaigns.title")}
        subtitle={
          selected
            ? `${selected.descriptive_name ?? "—"} · ${formatCustomerId(selected.customer_id)}${cur ? ` · ${cur}` : ""}`
            : t("campaigns.subtitle")
        }
        actions={
          <div className="flex items-center gap-2">
            <Select aria-label={t("campaigns.account")} value={selected?.id ?? ""} onChange={(e) => setAccountId(e.target.value)} className="w-56">
              {syncable.map((a) => (
                <option key={a.id} value={a.id}>
                  {(a.descriptive_name ?? formatCustomerId(a.customer_id)) + (a.currency_code ? ` (${a.currency_code})` : "")}
                </option>
              ))}
            </Select>
            <Select aria-label={t("campaigns.range")} value={preset} onChange={(e) => setPreset(e.target.value as Preset)} className="w-36">
              <option value="7">{t("campaigns.last", { n: 7 })}</option>
              <option value="14">{t("campaigns.last", { n: 14 })}</option>
              <option value="30">{t("campaigns.last", { n: 30 })}</option>
            </Select>
            <Button variant="primary" disabled={Boolean(openJob) || sync.isPending || !selected} onClick={() => selected && sync.mutate([selected.id])}>
              {openJob || sync.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} {t("campaigns.sync")}
            </Button>
            <Button disabled={sync.isPending} onClick={() => sync.mutate(undefined)} title={t("campaigns.syncAllHint")}>
              {t("campaigns.syncAll")}
            </Button>
          </div>
        }
      />
      <div className="grid gap-4 px-6 pb-8">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-2xs text-fg-faint">
          <span>
            {selected?.last_synced_at ? t("campaigns.lastSync", { at: formatDateTime(selected.last_synced_at, locale) }) : t("campaigns.neverSynced")}
          </span>
          {usage.data ? <span>{t("campaigns.usage", { used: usage.data.operations_used_24h, budget: usage.data.daily_budget })}</span> : null}
          {lastJob?.status === "failed" ? (
            <span className="text-danger">{t("campaigns.lastJobFailed", { code: lastJob.error_code ?? "?" })}</span>
          ) : null}
          <span>{t("campaigns.tzNote", { tz: r?.time_zone ?? selected?.time_zone ?? "—" })}</span>
        </div>

        {r && !r.coverage_complete ? (
          <div role="status" className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-xs">
            <AlertTriangle className="size-3.5 text-warning" />
            {r.synced_to ? t("campaigns.partialCoverage", { from: r.synced_from, to: r.synced_to }) : t("campaigns.noData")}
          </div>
        ) : null}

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
