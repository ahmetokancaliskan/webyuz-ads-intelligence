import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { EmptyState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useAdsAccounts } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { AdsAccount } from "@/lib/schemas";
import { formatCustomerId, formatDateTime, formatMicros } from "@/lib/utils";
import { useUi } from "@/stores/ui";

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

/** Coverage fields every report response carries. */
export interface Coverage {
  currency_code: string | null;
  time_zone: string | null;
  synced_from: string | null;
  synced_to: string | null;
  coverage_complete: boolean;
}

/**
 * Account + date range + sync state shared by the report pages. The chosen
 * account and range persist, so moving between Campaigns, Keywords and Search
 * terms keeps the same scope.
 */
export function useReportScope() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const accounts = useAdsAccounts();
  const { reportAccountId, reportDays, setReportAccountId, setReportDays } = useUi();
  const syncable = useMemo(() => (accounts.data ?? []).filter((a) => !a.is_manager && a.access.length > 0), [accounts.data]);
  const selected: AdsAccount | undefined = syncable.find((a) => a.id === reportAccountId) ?? syncable[0];
  const from = isoDaysAgo(Number(reportDays) - 1);
  const to = isoDaysAgo(0);

  const usage = useQuery({ queryKey: qk.syncUsage, queryFn: api.syncUsage });
  const jobs = useQuery({
    queryKey: qk.syncJobs,
    queryFn: api.syncJobs,
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 1500 : false),
  });
  const openJob = jobs.data?.find((j) => j.ads_account_id === selected?.id && (j.status === "queued" || j.status === "running"));
  const lastJob = jobs.data?.find((j) => j.ads_account_id === selected?.id);

  // When a job for this account finishes, reload the reports and tell the user how it went.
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

  return { ready: !accounts.isLoading && syncable.length > 0, accounts, syncable, selected, setAccountId: setReportAccountId, days: reportDays, setDays: setReportDays, from, to, usage, openJob, lastJob, sync };
}
export type ReportScope = ReturnType<typeof useReportScope>;

/** Number, percentage and money formatting in the UI locale; money always in the account currency. */
export function useFormatters(currency: string | null) {
  const { i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  return {
    locale,
    money: (v: number | null) => formatMicros(v, currency, locale),
    num: (v: number | null, digits = 0) => (v == null ? "—" : v.toLocaleString(locale, { maximumFractionDigits: digits })),
    pct: (v: number | null) => (v == null ? "—" : (v * 100).toLocaleString(locale, { maximumFractionDigits: 2 }) + " %"),
  };
}

export function ScopeActions({ scope, showRange = true }: { scope: ReportScope; showRange?: boolean }) {
  const { t } = useTranslation();
  const { syncable, selected, days, setAccountId, setDays, openJob, sync } = scope;
  return (
    <div className="flex items-center gap-2">
      <Select aria-label={t("campaigns.account")} value={selected?.id ?? ""} onChange={(e) => setAccountId(e.target.value)} className="w-56">
        {syncable.map((a) => (
          <option key={a.id} value={a.id}>
            {(a.descriptive_name ?? formatCustomerId(a.customer_id)) + (a.currency_code ? ` (${a.currency_code})` : "")}
          </option>
        ))}
      </Select>
      {showRange ? (
        <Select aria-label={t("campaigns.range")} value={days} onChange={(e) => setDays(e.target.value as typeof days)} className="w-36">
          <option value="7">{t("campaigns.last", { n: 7 })}</option>
          <option value="14">{t("campaigns.last", { n: 14 })}</option>
          <option value="30">{t("campaigns.last", { n: 30 })}</option>
        </Select>
      ) : null}
      <Button variant="primary" disabled={Boolean(openJob) || sync.isPending || !selected} onClick={() => selected && sync.mutate([selected.id])}>
        {openJob || sync.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} {t("campaigns.sync")}
      </Button>
      <Button disabled={sync.isPending} onClick={() => sync.mutate(undefined)} title={t("campaigns.syncAllHint")}>
        {t("campaigns.syncAll")}
      </Button>
    </div>
  );
}

export function scopeSubtitle(scope: ReportScope, fallback: string): string {
  const a = scope.selected;
  if (!a) return fallback;
  return `${a.descriptive_name ?? "—"} · ${formatCustomerId(a.customer_id)}${a.currency_code ? ` · ${a.currency_code}` : ""}`;
}

/** Last sync, API usage, last failure and time zone, then a coverage warning when the range is not fully synced. */
export function ScopeMeta({ scope, coverage }: { scope: ReportScope; coverage: Coverage | undefined }) {
  const { t } = useTranslation();
  const { locale } = useFormatters(null);
  const { selected, usage, lastJob } = scope;
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-2xs text-fg-faint">
        <span>{selected?.last_synced_at ? t("campaigns.lastSync", { at: formatDateTime(selected.last_synced_at, locale) }) : t("campaigns.neverSynced")}</span>
        {usage.data ? <span>{t("campaigns.usage", { used: usage.data.operations_used_24h, budget: usage.data.daily_budget })}</span> : null}
        {lastJob?.status === "failed" ? <span className="text-danger">{t("campaigns.lastJobFailed", { code: lastJob.error_code ?? "?" })}</span> : null}
        <span>{t("campaigns.tzNote", { tz: coverage?.time_zone ?? selected?.time_zone ?? "—" })}</span>
      </div>
      {coverage && !coverage.coverage_complete ? (
        <div role="status" className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-xs">
          <AlertTriangle className="size-3.5 text-warning" />
          {coverage.synced_to ? t("campaigns.partialCoverage", { from: coverage.synced_from, to: coverage.synced_to }) : t("campaigns.noData")}
        </div>
      ) : null}
    </>
  );
}

/** Loading skeleton or the "connect an account first" state, shown while `scope.ready` is false. */
export function ScopeGate({ scope, title, subtitle }: { scope: ReportScope; title: string; subtitle: string }) {
  const { t } = useTranslation();
  if (scope.accounts.isLoading) {
    return (
      <>
        <PageHeader title={title} />
        <div className="px-6">
          <Skeleton className="h-24 w-full" />
        </div>
      </>
    );
  }
  if (!scope.syncable.length) {
    return (
      <>
        <PageHeader title={title} subtitle={subtitle} />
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
  return null;
}
