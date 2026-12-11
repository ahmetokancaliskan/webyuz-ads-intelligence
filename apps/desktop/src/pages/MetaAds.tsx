import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, RefreshCw, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { useFormatters } from "@/components/reports/ReportScope";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useClients } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { MetaAccount, MetaReport } from "@/lib/schemas";
import { cn, formatDateTime } from "@/lib/utils";

type Signal = MetaReport["signals"][number];
const severityTone: Record<Signal["severity"], "danger" | "warning" | "neutral"> = { high: "danger", medium: "warning", info: "neutral" };

const RANGES = [7, 30, 90] as const;
type Range = (typeof RANGES)[number];

/** Meta account_status codes from the Ad Account reference. */
const STATUS_KEYS: Record<number, string> = {
  1: "active",
  2: "disabled",
  3: "unsettled",
  7: "pendingRiskReview",
  8: "pendingSettlement",
  9: "inGracePeriod",
  100: "pendingClosure",
  101: "closed",
};

export function accountStatusKey(code: number | null): string {
  return (code != null && STATUS_KEYS[code]) || "unknown";
}

/** Last `days` days ending at `end` (YYYY-MM-DD), both inclusive. */
export function rangeEnding(end: string, days: number): { from: string; to: string } {
  const d = new Date(`${end}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - (days - 1));
  return { from: d.toISOString().slice(0, 10), to: end };
}

function errorText(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.message : fallback;
}

export function MetaAdsPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const status = useQuery({ queryKey: qk.metaStatus, queryFn: api.metaStatus });
  const accounts = useQuery({ queryKey: qk.metaAccounts, queryFn: api.metaAccounts, enabled: Boolean(status.data?.token_configured) });
  const clients = useClients({});
  const [selectedId, setSelectedId] = useState("");
  const [days, setDays] = useState<Range>(30);

  const refresh = async () => {
    await qc.cancelQueries({ queryKey: ["meta"] });
    await qc.invalidateQueries({ queryKey: ["meta"] });
  };
  const discover = useMutation({
    mutationFn: api.metaDiscover,
    onSuccess: async (list) => {
      toast(t("meta.discovered", { count: list.filter((a) => a.visible).length }), "success");
      await refresh();
    },
    onError: (e) => toast(errorText(e, t("common.unknownError")), "danger"),
  });
  const sync = useMutation({
    mutationFn: ({ id, d }: { id: string; d: Range }) => api.metaSync(id, d),
    onSuccess: async () => {
      toast(t("meta.synced"), "success");
      await refresh();
    },
    onError: async (e) => {
      toast(errorText(e, t("common.unknownError")), "danger");
      await refresh();
    },
  });
  const assign = useMutation({
    mutationFn: ({ id, clientId }: { id: string; clientId: string | null }) => api.metaAssignClient(id, clientId),
    onSuccess: () => void refresh(),
    onError: (e) => toast(errorText(e, t("common.unknownError")), "danger"),
  });

  const list = accounts.data ?? [];
  const selected = list.find((a) => a.id === selectedId) ?? list.find((a) => a.visible) ?? list[0];
  const range = selected?.synced_to ? rangeEnding(selected.synced_to, days) : null;
  const report = useQuery({
    queryKey: qk.metaReport(selected?.id ?? "", range?.from ?? "", range?.to ?? ""),
    queryFn: () => api.metaReport(selected?.id ?? "", range?.from ?? "", range?.to ?? ""),
    enabled: Boolean(selected && range),
  });
  const r = report.data;
  const { money, num, pct } = useFormatters(selected?.currency_code ?? null);

  const signalText = (sig: Signal) => {
    const v = sig.values;
    const n = (k: string) => (typeof v[k] === "number" ? (v[k] as number) : null);
    const c = r?.campaigns.find((x) => x.campaign_id === sig.campaign_id);
    return t(`meta.signal.${sig.code}.body`, {
      status: t(`meta.accountStatus.${accountStatusKey(n("status"))}`),
      campaign: c?.name ?? (sig.campaign_id ? t("meta.unknownCampaign", { id: sig.campaign_id }) : ""),
      impressions: num(n("impressions")),
      spend: money(n("spend_micros")),
      ctr: pct(n("ctr")),
      accountCtr: pct(n("account_ctr")),
      cpc: money(n("cpc_micros")),
      accountCpc: money(n("account_cpc_micros")),
      share: pct(n("share")),
      date: typeof v.last_delivery === "string" ? v.last_delivery : "",
    });
  };

  const header = <PageHeader title={t("meta.title")} subtitle={t("meta.subtitle", { version: status.data?.api_version ?? "" })} />;

  if (status.isLoading) {
    return (
      <>
        {header}
        <div className="px-6">
          <Skeleton className="h-40 w-full" />
        </div>
      </>
    );
  }
  if (status.isError || !status.data) {
    return (
      <>
        {header}
        <div className="px-6">
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void status.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        </div>
      </>
    );
  }
  if (!status.data.token_configured) {
    return (
      <>
        {header}
        <div className="px-6">
          <Panel>
            <EmptyState
              title={t("meta.noToken")}
              body={t("meta.noTokenBody")}
              action={
                <Button asChild variant="primary">
                  <Link to="/settings?tab=meta">{t("meta.openSettings")}</Link>
                </Button>
              }
            />
          </Panel>
        </div>
      </>
    );
  }

  const busySync = sync.isPending ? sync.variables?.id : undefined;

  return (
    <>
      <PageHeader
        title={t("meta.title")}
        subtitle={t("meta.subtitle", { version: status.data.api_version })}
        actions={
          <Button onClick={() => discover.mutate()} disabled={discover.isPending}>
            <RefreshCw className={cn("size-3.5", discover.isPending && "animate-spin")} /> {t("meta.discover")}
          </Button>
        }
      />
      <div className="grid gap-4 px-6 pb-8">
        <div className="flex gap-2 rounded-md border border-border bg-surface px-3 py-2 text-xs text-fg-muted">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          <p>{t("meta.honesty")}</p>
        </div>

        <Panel title={t("meta.accountsTitle")} actions={<Badge>{status.data.visible_accounts}</Badge>}>
          {accounts.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-8 w-full" />
            </div>
          ) : !list.length ? (
            <EmptyState title={t("meta.noAccounts")} body={t("meta.noAccountsBody")} />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-left text-2xs text-fg-faint uppercase">
                  <tr className="border-b border-border">
                    <th className="px-4 py-2 font-medium">{t("meta.col.account")}</th>
                    <th className="px-2 py-2 font-medium">{t("meta.col.status")}</th>
                    <th className="px-2 py-2 font-medium">{t("meta.col.currency")}</th>
                    <th className="px-2 py-2 font-medium">{t("meta.col.client")}</th>
                    <th className="px-2 py-2 font-medium">{t("meta.col.lastSync")}</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {list.map((a: MetaAccount) => (
                    <tr
                      key={a.id}
                      className={cn("border-b border-border last:border-b-0", a.id === selected?.id && "bg-accent-soft/40", !a.visible && "text-fg-faint")}
                    >
                      <td className="px-4 py-2">
                        <button type="button" className="text-left font-medium hover:underline" onClick={() => setSelectedId(a.id)}>
                          {a.name ?? a.account_id}
                        </button>
                        <div className="font-mono text-2xs text-fg-faint">
                          {a.account_id}
                          {a.business_name ? ` · ${a.business_name}` : ""}
                        </div>
                      </td>
                      <td className="px-2 py-2">
                        {!a.visible ? (
                          <Badge tone="neutral">{t("meta.notVisible")}</Badge>
                        ) : (
                          <Badge tone={a.account_status === 1 ? "success" : "warning"}>{t(`meta.accountStatus.${accountStatusKey(a.account_status)}`)}</Badge>
                        )}
                      </td>
                      <td className="px-2 py-2 font-mono">{a.currency_code ?? "—"}</td>
                      <td className="px-2 py-2">
                        <Select
                          aria-label={t("meta.col.client")}
                          className="w-44"
                          value={a.client_id ?? ""}
                          onChange={(e) => assign.mutate({ id: a.id, clientId: e.target.value || null })}
                        >
                          <option value="">{t("meta.noClient")}</option>
                          {(clients.data?.items ?? []).map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>
                          ))}
                        </Select>
                      </td>
                      <td className="px-2 py-2 text-fg-muted">
                        {a.last_synced_at ? formatDateTime(a.last_synced_at, locale) : t("meta.neverSynced")}
                        {a.last_sync_status === "failed" ? (
                          <div className="flex items-center gap-1 text-2xs text-danger">
                            <TriangleAlert className="size-3" /> {t("meta.syncFailed", { code: a.last_sync_error ?? "?" })}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-4 py-2 text-right">
                        <Button size="sm" disabled={!a.visible || Boolean(busySync)} onClick={() => sync.mutate({ id: a.id, d: days })}>
                          {busySync === a.id ? t("meta.syncing") : t("meta.sync", { n: days })}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        {selected ? (
          <Panel
            title={t("meta.reportTitle", { name: selected.name ?? selected.account_id })}
            actions={
              <Select aria-label={t("campaigns.range")} value={days} onChange={(e) => setDays(Number(e.target.value) as Range)} className="w-36">
                {RANGES.map((n) => (
                  <option key={n} value={n}>
                    {t("campaigns.last", { n })}
                  </option>
                ))}
              </Select>
            }
          >
            {!range ? (
              <EmptyState title={t("meta.notSynced")} body={t("meta.notSyncedBody")} />
            ) : report.isError ? (
              <ErrorState title={t("common.unknownError")} onRetry={() => void report.refetch()} retryLabel={t("common.retry")} />
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2 text-2xs text-fg-muted">
                  <span>{t("meta.period", { from: range.from, to: range.to })}</span>
                  {selected.time_zone ? <span>· {selected.time_zone}</span> : null}
                  {r && !r.coverage_complete ? <Badge tone="warning">{t("meta.partial", { n: days })}</Badge> : null}
                </div>
                <div className="grid grid-cols-2 divide-x divide-border border-b border-border xl:grid-cols-6">
                  {[
                    [t("meta.kpi.spend"), money(r?.totals.spend_micros ?? null)],
                    [t("meta.kpi.impressions"), num(r?.totals.impressions ?? null)],
                    [t("meta.kpi.clicks"), num(r?.totals.clicks ?? null)],
                    [t("meta.kpi.ctr"), pct(r?.totals.ctr ?? null)],
                    [t("meta.kpi.cpc"), money(r?.totals.cpc_micros ?? null)],
                    [t("meta.kpi.cpm"), money(r?.totals.cpm_micros ?? null)],
                  ].map(([label, value]) => (
                    <div key={label} className="px-4 py-3">
                      <div className="text-2xs text-fg-faint">{label}</div>
                      <div className="mt-1 text-sm font-semibold tabular-nums">{report.isLoading ? <Skeleton className="h-4 w-16" /> : value}</div>
                    </div>
                  ))}
                </div>
                {report.isLoading ? null : !r?.campaigns.length ? (
                  <EmptyState title={t("meta.noCampaigns")} />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs tabular-nums">
                      <thead className="text-left text-2xs text-fg-faint uppercase">
                        <tr className="border-b border-border">
                          <th className="px-4 py-2 font-medium">{t("meta.col.campaign")}</th>
                          <th className="px-2 py-2 font-medium">{t("meta.col.status")}</th>
                          <th className="px-2 py-2 font-medium">{t("meta.col.objective")}</th>
                          <th className="px-2 py-2 text-right font-medium">{t("meta.col.budget")}</th>
                          <th className="px-2 py-2 text-right font-medium">{t("meta.kpi.spend")}</th>
                          <th className="px-2 py-2 text-right font-medium">{t("meta.kpi.impressions")}</th>
                          <th className="px-2 py-2 text-right font-medium">{t("meta.kpi.clicks")}</th>
                          <th className="px-2 py-2 text-right font-medium">{t("meta.kpi.ctr")}</th>
                          <th className="px-4 py-2 text-right font-medium">{t("meta.kpi.cpc")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {r.campaigns.map((c) => (
                          <tr key={c.campaign_id} className="border-b border-border last:border-b-0">
                            <td className="px-4 py-2">
                              <div className="font-medium">{c.name ?? t("meta.unknownCampaign", { id: c.campaign_id })}</div>
                            </td>
                            <td className="px-2 py-2">
                              <Badge tone={c.effective_status === "ACTIVE" ? "success" : "neutral"}>{c.effective_status ?? "—"}</Badge>
                            </td>
                            <td className="px-2 py-2 text-fg-muted">{c.objective ?? "—"}</td>
                            <td className="px-2 py-2 text-right">
                              {c.daily_budget_micros != null
                                ? t("meta.dailyBudget", { amount: money(c.daily_budget_micros) })
                                : c.lifetime_budget_micros != null
                                  ? t("meta.lifetimeBudget", { amount: money(c.lifetime_budget_micros) })
                                  : "—"}
                            </td>
                            <td className="px-2 py-2 text-right">{money(c.spend_micros)}</td>
                            <td className="px-2 py-2 text-right">{num(c.impressions)}</td>
                            <td className="px-2 py-2 text-right">{num(c.clicks)}</td>
                            <td className="px-2 py-2 text-right">{pct(c.ctr)}</td>
                            <td className="px-4 py-2 text-right">{money(c.cpc_micros)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </Panel>
        ) : null}

        {selected && range && r ? (
          <Panel title={t("meta.signalsTitle")} actions={<Badge>{r.signals.length}</Badge>}>
            {!r.signals.length ? (
              <EmptyState title={t("meta.noSignals")} body={t("meta.noSignalsBody")} />
            ) : (
              <ul className="divide-y divide-border">
                {r.signals.map((sig, i) => (
                  <li key={`${sig.code}-${sig.campaign_id ?? ""}-${i}`} className="flex gap-3 px-4 py-2.5 text-xs">
                    <Badge tone={severityTone[sig.severity]}>{t(`meta.severity.${sig.severity}`)}</Badge>
                    <div className="min-w-0">
                      <div className="font-medium">
                        <span className="mr-1.5 text-fg-faint tabular-nums">{sig.code}</span>
                        {t(`meta.signal.${sig.code}.title`, { defaultValue: sig.code })}
                      </div>
                      <p className="mt-0.5 text-fg-muted">{signalText(sig)}</p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        ) : null}
      </div>
    </>
  );
}
