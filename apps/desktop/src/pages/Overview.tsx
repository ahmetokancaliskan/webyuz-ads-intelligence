import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, PlugZap } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { delta, isoDaysAgo, useFormatters } from "@/components/reports/ReportScope";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import {
  Badge,
  PageHeader,
  Panel,
  Skeleton,
  StatusDot,
} from "@/components/ui/misc";
import {
  qk,
  useAdsAccounts,
  useBackups,
  useClients,
  useCredentials,
  useGoogleConnections,
  useSystemInfo,
} from "@/hooks/queries";
import { api } from "@/lib/api";
import type { AccountsOverview, Metrics } from "@/lib/schemas";
import { formatCustomerId, formatDateTime } from "@/lib/utils";
import { useUi } from "@/stores/ui";

const KPI: { key: string; pick: (m: Metrics) => number | null; kind: "money" | "int" | "dec" | "pct"; upIsGood: boolean }[] = [
  { key: "cost", pick: (m) => m.cost_micros, kind: "money", upIsGood: false },
  { key: "impressions", pick: (m) => m.impressions, kind: "int", upIsGood: true },
  { key: "clicks", pick: (m) => m.clicks, kind: "int", upIsGood: true },
  { key: "ctr", pick: (m) => m.ctr, kind: "pct", upIsGood: true },
  { key: "avgCpc", pick: (m) => m.average_cpc_micros, kind: "money", upIsGood: false },
  { key: "conversions", pick: (m) => m.conversions, kind: "dec", upIsGood: true },
  { key: "costPerConv", pick: (m) => m.cost_per_conversion_micros, kind: "money", upIsGood: false },
  { key: "roas", pick: (m) => m.roas, kind: "dec", upIsGood: true },
];

/** Placeholder row: until an account is synced there are no figures, so none are shown. */
function PendingMetrics({ badge }: { badge: string }) {
  const { t } = useTranslation();
  return (
    <Panel title={t("overview.metricsTitle")} actions={<Badge>{badge}</Badge>}>
      <div className="grid grid-cols-4 divide-x divide-y divide-border xl:grid-cols-8 xl:divide-y-0">
        {KPI.map((k) => (
          <div key={k.key} className="px-4 py-3">
            <div className="truncate text-2xs text-fg-faint">{t(`overview.metrics.${k.key}`)}</div>
            <div className="mt-1 font-display text-lg text-fg-faint tabular" aria-label={t("overview.noData")}>
              —
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function CurrencyKpis({ group, locale }: { group: AccountsOverview["currencies"][number]; locale: string }) {
  const { t } = useTranslation();
  const f = useFormatters(group.currency_code);
  const fmt = (kind: string, v: number | null) => (kind === "money" ? f.money(v) : kind === "pct" ? f.pct(v) : kind === "dec" ? f.num(v, 2) : f.num(v));
  return (
    <Panel
      title={t("overview.currencyTitle", { cur: group.currency_code ?? "—", n: group.accounts })}
      actions={group.incomplete_accounts ? <Badge tone="warning">{t("overview.incomplete", { n: group.incomplete_accounts })}</Badge> : null}
    >
      <div className="grid grid-cols-4 divide-x divide-y divide-border xl:grid-cols-8 xl:divide-y-0">
        {KPI.map((k) => {
          const v = k.pick(group.totals);
          const d = delta(v, k.pick(group.previous_totals));
          const good = d == null ? null : k.upIsGood ? d >= 0 : d <= 0;
          return (
            <div key={k.key} className="px-4 py-3">
              <div className="truncate text-2xs text-fg-faint">{t(`overview.metrics.${k.key}`)}</div>
              <div className="mt-1 text-sm font-semibold tabular-nums">{fmt(k.kind, v)}</div>
              <div className={`mt-0.5 text-2xs tabular-nums ${good == null ? "text-fg-faint" : good ? "text-success" : "text-danger"}`}>
                {d == null ? "—" : `${d >= 0 ? "+" : ""}${(d * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %`}
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function AccountRow({ a, locale, open }: { a: AccountsOverview["accounts"][number]; locale: string; open: (id: string) => void }) {
  const { t } = useTranslation();
  const f = useFormatters(a.currency_code);
  const synced = a.synced_to != null;
  const d = delta(a.totals.cost_micros, a.previous_totals.cost_micros);
  return (
    <tr className="hover:bg-bg-subtle">
      <td className="px-4 py-2">
        <button type="button" className="text-left font-medium hover:underline" onClick={() => open(a.account_id)} title={t("overview.openAccount")}>
          {a.account_name ?? formatCustomerId(a.customer_id)}
        </button>
        <div className="text-2xs text-fg-faint">{formatCustomerId(a.customer_id)}</div>
      </td>
      <td className="px-3 py-2 text-fg-muted">{a.currency_code ?? "—"}</td>
      <td className="px-3 py-2">
        {!synced ? (
          <Badge>{t("overview.notSynced")}</Badge>
        ) : a.coverage_complete ? (
          <span className="text-2xs text-fg-faint">{a.last_synced_at ? formatDateTime(a.last_synced_at, locale) : "—"}</span>
        ) : (
          <Badge tone="warning">{t("overview.partial")}</Badge>
        )}
      </td>
      <td className="px-3 py-2 text-right">{synced ? f.money(a.totals.cost_micros) : "—"}</td>
      <td className="px-3 py-2 text-right text-2xs">{synced && d != null ? `${d >= 0 ? "+" : ""}${(d * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %` : "—"}</td>
      <td className="px-3 py-2 text-right">{synced ? f.num(a.totals.clicks) : "—"}</td>
      <td className="px-3 py-2 text-right">{synced ? f.pct(a.totals.ctr) : "—"}</td>
      <td className="px-3 py-2 text-right">{synced ? f.num(a.totals.conversions, 2) : "—"}</td>
      <td className="px-3 py-2 text-right">{synced ? f.money(a.totals.cost_per_conversion_micros) : "—"}</td>
      <td className="px-4 py-2 text-right">{synced ? f.num(a.totals.roas, 2) : "—"}</td>
    </tr>
  );
}

export function AccountsDashboard() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { locale } = useFormatters(null);
  const { reportDays, setReportDays, setReportAccountId } = useUi();
  const from = isoDaysAgo(Number(reportDays) - 1);
  const to = isoDaysAgo(0);
  const overview = useQuery({ queryKey: qk.accountsOverview(from, to), queryFn: () => api.accountsOverview(from, to) });
  const o = overview.data;
  const open = (id: string) => {
    setReportAccountId(id);
    void navigate("/campaigns");
  };

  if (overview.isLoading) return <Skeleton className="h-24 w-full" />;
  if (!o?.accounts.length) return <PendingMetrics badge={t("overview.metricsPending")} />;
  if (!o.currencies.length) return <PendingMetrics badge={t("overview.metricsSyncPending")} />;

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Select aria-label={t("campaigns.range")} value={reportDays} onChange={(e) => setReportDays(e.target.value as typeof reportDays)} className="w-36">
          <option value="7">{t("campaigns.last", { n: 7 })}</option>
          <option value="14">{t("campaigns.last", { n: 14 })}</option>
          <option value="30">{t("campaigns.last", { n: 30 })}</option>
        </Select>
        <span className="text-2xs text-fg-faint">{t("campaigns.vsPrevious", { from: o.previous_from, to: o.previous_to })}</span>
        {o.currencies.length > 1 ? (
          <span className="flex items-center gap-1 text-2xs text-fg-muted">
            <AlertTriangle className="size-3 text-warning" />
            {t("overview.multiCurrency")}
          </span>
        ) : null}
      </div>
      {o.currencies.map((g) => (
        <CurrencyKpis key={g.currency_code ?? "-"} group={g} locale={locale} />
      ))}
      <Panel title={t("overview.accountsTitle")} actions={<Badge>{o.accounts.length}</Badge>}>
        <div className="overflow-x-auto">
          <table className="w-full text-xs tabular-nums">
            <thead className="text-left text-2xs text-fg-faint uppercase">
              <tr className="border-b border-border">
                <th className="px-4 py-2 font-medium">{t("overview.col.account")}</th>
                <th className="px-3 py-2 font-medium">{t("overview.col.currency")}</th>
                <th className="px-3 py-2 font-medium">{t("overview.col.sync")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.cost")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("overview.col.costChange")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.clicks")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.ctr")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.conversions")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("overview.metrics.costPerConv")}</th>
                <th className="px-4 py-2 text-right font-medium">{t("overview.metrics.roas")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {o.accounts.map((a) => (
                <AccountRow key={a.account_id} a={a} locale={locale} open={open} />
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

export function OverviewPage() {
  const { t, i18n } = useTranslation();
  const clients = useClients({});
  const creds = useCredentials();
  const backups = useBackups();
  const sys = useSystemInfo();
  const conns = useGoogleConnections();
  const accounts = useAdsAccounts();
  const connCount = conns.data?.length ?? 0;
  const accountCount = accounts.data?.length ?? 0;
  const setupDone = connCount > 0 && accountCount > 0;
  const configured = creds.data?.items.filter((i) => i.configured).length ?? 0;
  const total = creds.data?.items.length ?? 3;
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";

  return (
    <>
      <PageHeader
        title={t("overview.title")}
        subtitle={t("overview.subtitle")}
      />
      <div className="grid gap-4 px-6 pb-8">
        {setupDone ? null : (
          <Panel>
            <div className="flex items-start gap-4 p-5">
              <div className="grid size-9 shrink-0 place-items-center rounded-md bg-accent-soft text-accent">
                <PlugZap className="size-4" />
              </div>
              <div className="min-w-0 flex-1">
                <h2 className="text-sm font-semibold">
                  {t("overview.noGoogleTitle")}
                </h2>
                <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
                  {t("overview.noGoogleBody")}
                </p>
                <ol className="mt-3 space-y-1.5 text-xs">
                  <li className="flex items-center gap-2">
                    <StatusDot
                      tone={configured === total ? "success" : "warning"}
                    />
                    <span className="text-fg">{t("overview.step1")}</span>
                    <Badge
                      tone={configured === total ? "success" : "warning"}
                      className="tabular"
                    >
                      {configured}/{total}
                    </Badge>
                  </li>
                  <li
                    className={
                      connCount
                        ? "flex items-center gap-2"
                        : "flex items-center gap-2 text-fg-muted"
                    }
                  >
                    <StatusDot tone={connCount ? "success" : "neutral"} />{" "}
                    <Link to="/google-accounts" className="hover:underline">
                      {t("overview.step2")}
                    </Link>
                  </li>
                  <li className="flex items-center gap-2 text-fg-muted">
                    <StatusDot tone="neutral" /> {t("overview.step3")}
                  </li>
                </ol>
              </div>
              <Button asChild size="sm" variant="primary">
                <Link to="/settings?tab=google">
                  {t("overview.openSettings")} <ArrowRight />
                </Link>
              </Button>
            </div>
          </Panel>
        )}

        <AccountsDashboard />

        <Panel title={t("overview.localTitle")}>
          <dl className="grid grid-cols-2 divide-x divide-border lg:grid-cols-5">
            <Stat
              label={t("overview.clients")}
              value={
                clients.isLoading ? null : String(clients.data?.total ?? 0)
              }
            />
            <Stat
              label={t("overview.googleConnections")}
              value={conns.isLoading ? null : String(connCount)}
            />
            <Stat
              label={t("overview.adsAccounts")}
              value={accounts.isLoading ? null : String(accountCount)}
            />
            <Stat
              label={t("overview.secureStore")}
              value={
                sys.isLoading
                  ? null
                  : sys.data?.secure_store_available
                    ? t("overview.available")
                    : t("overview.unavailable")
              }
              tone={sys.data?.secure_store_available ? "success" : "danger"}
            />
            <Stat
              label={t("overview.lastBackup")}
              value={
                backups.isLoading
                  ? null
                  : backups.data?.[0]
                    ? formatDateTime(backups.data[0].created_at, locale)
                    : t("overview.never")
              }
            />
          </dl>
        </Panel>
      </div>
    </>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: string | null;
  tone?: "success" | "danger";
}) {
  return (
    <div className="px-4 py-3">
      <dt className="text-2xs text-fg-faint">{label}</dt>
      <dd className="mt-1 flex items-center gap-1.5 text-sm font-medium tabular">
        {value === null ? (
          <Skeleton className="h-4 w-12" />
        ) : (
          <>
            {tone ? <StatusDot tone={tone} /> : null}
            {value}
          </>
        )}
      </dd>
    </div>
  );
}
