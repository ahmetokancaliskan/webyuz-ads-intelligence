import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Play } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useFormatters } from "@/components/reports/ReportScope";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, usePatchSettings, useSettings } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import { autopilotRules } from "@/lib/schemas";
import { formatCustomerId, formatDateTime, formatMicros } from "@/lib/utils";

/** Toggle one value in a list, keeping the order stable. */
export function toggle(list: string[], value: string, on: boolean): string[] {
  return on ? (list.includes(value) ? list : [...list, value]) : list.filter((v) => v !== value);
}

/**
 * The user's mandate for the autopilot (ADR-029): which rules, which accounts and
 * how many changes a day. Shows what it would do now; nothing is created here.
 */
export function AutopilotPanel() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const s = useSettings();
  const patch = usePatchSettings();
  const { locale } = useFormatters(null);
  const status = useQuery({ queryKey: [...qk.autopilot, s.data?.autopilot_rules.join(",") ?? ""], queryFn: api.autopilotStatus, enabled: Boolean(s.data) });
  const run = useMutation({
    mutationFn: api.runAutopilot,
    onSuccess: async (r) => {
      const applied = r.accounts.reduce((n, a) => n + a.applied, 0);
      const stopped = r.accounts.filter((a) => a.stopped).length;
      toast(stopped ? t("autopilot.ranStopped", { applied, stopped }) : t("autopilot.ran", { applied }), stopped ? "danger" : "success");
      await qc.cancelQueries();
      await Promise.all([qc.invalidateQueries({ queryKey: qk.autopilot }), qc.invalidateQueries({ queryKey: qk.settings }), qc.invalidateQueries({ queryKey: ["changes"] })]);
    },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.unknownError"), "danger"),
  });

  if (!s.data) return <Skeleton className="h-40 w-full" />;
  const cfg = s.data;
  const active = cfg.operating_mode === "autopilot";

  return (
    <Panel
      className="mt-4 max-w-3xl"
      title={t("autopilot.title")}
      actions={
        <div className="flex items-center gap-2">
          <Badge tone={active ? "success" : "neutral"}>{active ? t("autopilot.on") : t("autopilot.off")}</Badge>
          <Button size="sm" disabled={!active || run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? <Loader2 className="animate-spin" /> : <Play />} {t("autopilot.runNow")}
          </Button>
        </div>
      }
    >
      <p className="border-b border-border px-4 py-2.5 text-2xs text-fg-muted">{t("autopilot.scope")}</p>

      <div className="grid grid-cols-[220px_1fr] gap-6 border-b border-border px-4 py-3">
        <div>
          <div className="text-xs font-medium">{t("autopilot.rules")}</div>
          <div className="mt-0.5 text-2xs text-fg-faint">{t("autopilot.rulesDesc")}</div>
        </div>
        <div className="grid gap-1.5">
          {autopilotRules.map((id) => (
            <label key={id} className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={cfg.autopilot_rules.includes(id)} onChange={(e) => patch.mutate({ autopilot_rules: toggle(cfg.autopilot_rules, id, e.target.checked) })} />
              <span className="text-fg-faint tabular-nums">{id}</span> {t(`audit.rules.${id}.title`)}
            </label>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-[220px_1fr] gap-6 border-b border-border px-4 py-3">
        <div>
          <div className="text-xs font-medium">{t("autopilot.limit")}</div>
          <div className="mt-0.5 text-2xs text-fg-faint">{t("autopilot.limitDesc")}</div>
        </div>
        <Select aria-label={t("autopilot.limit")} className="w-28" value={cfg.autopilot_daily_limit} onChange={(e) => patch.mutate({ autopilot_daily_limit: Number(e.target.value) })}>
          {[1, 2, 3, 5, 10, 20].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </Select>
      </div>

      <div className="px-4 py-3">
        <div className="text-xs font-medium">{t("autopilot.accounts")}</div>
        <div className="mt-0.5 mb-2 text-2xs text-fg-faint">{t("autopilot.accountsDesc")}</div>
        {status.isLoading ? (
          <Skeleton className="h-8 w-full" />
        ) : !status.data?.accounts.length ? (
          <EmptyState title={t("autopilot.noAccounts")} />
        ) : (
          <ul className="divide-y divide-border rounded-md border border-border">
            {status.data.accounts.map((a) => (
              <li key={a.account_id} className="grid gap-1 px-3 py-2 text-xs">
                <label className="flex flex-wrap items-center gap-2">
                  <input
                    type="checkbox"
                    checked={cfg.autopilot_account_ids.includes(a.account_id)}
                    onChange={(e) => patch.mutate({ autopilot_account_ids: toggle(cfg.autopilot_account_ids, a.account_id, e.target.checked) })}
                  />
                  <span className="font-medium">{a.account_name ?? formatCustomerId(a.customer_id)}</span>
                  <span className="text-fg-faint">{formatCustomerId(a.customer_id)}</span>
                  <Badge>{t("autopilot.used", { used: a.used_24h, limit: cfg.autopilot_daily_limit })}</Badge>
                  {!a.data_fresh ? <Badge tone="warning">{t("autopilot.stale")}</Badge> : null}
                </label>
                <div className="text-2xs text-fg-faint">
                  {a.last_synced_at ? t("campaigns.lastSync", { at: formatDateTime(a.last_synced_at, locale) }) : t("campaigns.neverSynced")}
                  {" · "}
                  {cfg.autopilot_rules.length ? t("autopilot.candidates", { n: a.candidates.length }) : t("autopilot.noRules")}
                </div>
                {a.candidates.length ? (
                  <ul className="ml-6 list-disc text-2xs text-fg-muted">
                    {a.candidates.slice(0, 5).map((c) => (
                      <li key={c.fingerprint}>
                        <span className="tabular-nums">{c.rule_id}</span> · “{c.entity_label}”{c.impact_high_micros ? ` · ${formatMicros(c.impact_high_micros, a.currency_code, locale)}` : ""}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}
