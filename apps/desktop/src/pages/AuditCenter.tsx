import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Clock, FilePlus2, Loader2, Play, RotateCcw, X } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";

import { ScopeActions, ScopeGate, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { AuditFinding, AuditRun, FindingStatus, Severity } from "@/lib/schemas";
import { formatDateTime, formatMicros } from "@/lib/utils";
import { isProposable, useProposeChange } from "@/pages/History";

const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "info"];
const CATEGORIES = ["CNV", "KW", "ST", "CMP", "BUD", "AD", "LOC", "TEC"] as const;
const severityTone: Record<Severity, "danger" | "warning" | "accent" | "neutral"> = {
  critical: "danger",
  high: "danger",
  medium: "warning",
  low: "neutral",
  info: "accent",
};
/** Evidence keys that hold a 0–1 ratio and read as a percentage. */
const RATIO_KEYS = new Set(["ctr", "best_ctr", "ctr_7d", "ctr_before", "visible_share", "share", "impression_share", "budget_lost", "rank_lost"]);

export type StateFilter = "open" | FindingStatus | "all";

/**
 * Evidence values as display strings: `*_micros` as money (in the evidence's own
 * `currency` when it carries one, else the account currency), ratios as %, enums translated.
 */
export function formatEvidence(evidence: AuditFinding["evidence"], accountCurrency: string | null, locale: string, t: TFunction): Record<string, string> {
  const currency = typeof evidence.currency === "string" ? evidence.currency : accountCurrency;
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(evidence)) {
    if (v == null) out[k] = "—";
    else if (typeof v === "boolean") out[k] = v ? t("audit.yes") : t("audit.no");
    else if (typeof v === "number")
      out[k] = k.endsWith("_micros")
        ? formatMicros(v, currency, locale)
        : RATIO_KEYS.has(k)
          ? (v * 100).toLocaleString(locale, { maximumFractionDigits: 2 }) + " %"
          : v.toLocaleString(locale, { maximumFractionDigits: 2 });
    else if (k === "ad_strength") out[k] = t(`ads.strength.${v}`, { defaultValue: v });
    else if (k === "bidding_strategy") out[k] = t(`audit.bidding.${v}`, { defaultValue: v });
    else if (k === "category") out[k] = t(`conversions.category.${v}`, { defaultValue: v });
    else out[k] = v;
  }
  return out;
}

export function filterFindings(findings: AuditFinding[], state: StateFilter, category: string): AuditFinding[] {
  return findings.filter(
    (f) => (state === "all" || (state === "open" ? f.state == null : f.state === state)) && (!category || f.category === category),
  );
}

function scoreTone(v: number): string {
  return v >= 80 ? "text-success" : v >= 50 ? "text-warning" : "text-danger";
}

export function AuditCenterPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const scope = useReportScope();
  const { selected } = scope;
  const accountId = selected?.id ?? "";
  const [stateFilter, setStateFilter] = useState<StateFilter>("open");
  const [category, setCategory] = useState("");

  const latest = useQuery({ queryKey: qk.auditLatest(accountId), queryFn: () => api.latestAudit(accountId), enabled: Boolean(selected) });
  const run = useMutation({
    mutationFn: () => api.runAudit(accountId),
    onSuccess: (r) => {
      qc.setQueryData(qk.auditLatest(r.account_id), r);
      toast(t("audit.done", { n: r.findings.length }), "success");
    },
    onError: (e) => {
      const code = e instanceof ApiError ? e.code : "";
      toast(code === "not_synced" ? t("audit.notSynced") : code === "manager_account" ? t("audit.managerAccount") : e instanceof ApiError ? e.message : t("common.unknownError"), "danger");
    },
  });
  const decide = useMutation({
    mutationFn: (v: { fingerprint: string; status: FindingStatus | null }) =>
      api.setFindingState(accountId, v.fingerprint, v.status, v.status === "snoozed" ? 30 : undefined),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.auditLatest(accountId) }),
    onError: () => toast(t("audit.stateFailed"), "danger"),
  });

  const propose = useProposeChange();
  const r = latest.data;
  const findings = useMemo(() => filterFindings(r?.findings ?? [], stateFilter, category), [r, stateFilter, category]);

  if (!scope.ready) return <ScopeGate scope={scope} title={t("audit.title")} subtitle={t("audit.subtitle")} />;

  const runButton = (
    <Button variant="primary" disabled={run.isPending || !selected} onClick={() => run.mutate()}>
      {run.isPending ? <Loader2 className="animate-spin" /> : <Play />} {run.isPending ? t("audit.running") : r ? t("audit.rerun") : t("audit.run")}
    </Button>
  );

  return (
    <>
      <PageHeader
        title={t("audit.title")}
        subtitle={scopeSubtitle(scope, t("audit.subtitle"))}
        actions={
          <div className="flex items-center gap-2">
            <ScopeActions scope={scope} showRange={false} />
            {runButton}
          </div>
        }
      />
      <div className="grid gap-4 px-6 pb-8">
        <p className="text-2xs text-fg-faint">{t("audit.subtitle")}</p>
        {latest.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : latest.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void latest.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : !r ? (
          <Panel>
            <EmptyState
              title={t("audit.neverRun")}
              body={selected?.last_synced_at ? t("audit.neverRunBody") : t("audit.notSynced")}
              action={selected?.last_synced_at ? runButton : undefined}
            />
          </Panel>
        ) : (
          <>
            <RunSummary run={r} lastSyncedAt={selected?.last_synced_at ?? null} />
            <Panel
              title={t("audit.findings")}
              actions={<Badge>{findings.length === r.findings.length ? r.findings.length : `${findings.length} / ${r.findings.length}`}</Badge>}
            >
              <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2">
                <Select aria-label={t("audit.findings")} value={stateFilter} onChange={(e) => setStateFilter(e.target.value as StateFilter)} className="w-44">
                  {(["open", "accepted", "rejected", "snoozed", "all"] as const).map((s) => (
                    <option key={s} value={s}>
                      {t(`audit.filter.${s}`)}
                    </option>
                  ))}
                </Select>
                <Select aria-label={t("audit.allCategories")} value={category} onChange={(e) => setCategory(e.target.value)} className="w-52">
                  <option value="">{t("audit.allCategories")}</option>
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {t(`audit.categories.${c}`)}
                    </option>
                  ))}
                </Select>
              </div>
              {!findings.length ? (
                <EmptyState title={t("audit.noFindings")} body={r.findings.length ? undefined : t("audit.noFindingsBody")} />
              ) : (
                <div className="divide-y divide-border">
                  {SEVERITIES.flatMap((sev) => findings.filter((f) => f.severity === sev)).map((f) => (
                    <FindingRow
                      key={f.fingerprint}
                      f={f}
                      currency={r.currency_code}
                      busy={decide.isPending || propose.isPending}
                      onDecide={(status) => decide.mutate({ fingerprint: f.fingerprint, status })}
                      onPropose={() => propose.mutate({ accountId, fingerprint: f.fingerprint })}
                    />
                  ))}
                </div>
              )}
            </Panel>
            {r.skipped_rules.length ? (
              <details className="text-xs text-fg-muted">
                <summary className="cursor-pointer">{t("audit.skipped", { n: r.skipped_rules.length })}</summary>
                <ul className="mt-1 grid gap-0.5 pl-4">
                  {r.skipped_rules.map((s) => (
                    <li key={s.rule_id}>
                      {s.rule_id} · {t(`audit.rules.${s.rule_id}.title`, { defaultValue: s.rule_id })} — {t(`audit.skippedReason.${s.reason}`, { defaultValue: s.reason })}
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </>
        )}
      </div>
    </>
  );
}

function RunSummary({ run, lastSyncedAt }: { run: AuditRun; lastSyncedAt: string | null }) {
  const { t } = useTranslation();
  const { locale } = useFormatters(null);
  const pct = Math.round(run.coverage * 100);
  const stale = lastSyncedAt != null && new Date(lastSyncedAt) > new Date(run.started_at);
  return (
    <>
      <div className="text-2xs text-fg-faint">
        {t("audit.meta", { from: run.date_from, to: run.date_to, rules: run.rules_run, at: formatDateTime(run.started_at, locale) })}
      </div>
      {stale ? (
        <div role="status" className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-xs">
          <AlertTriangle className="size-3.5 text-warning" />
          {t("audit.stale", { at: formatDateTime(run.started_at, locale) })}
        </div>
      ) : null}
      <Panel>
        <div className="flex flex-wrap items-start gap-6 p-4">
          <div className="min-w-44">
            <div className="text-2xs text-fg-faint uppercase">{t("audit.health")}</div>
            {run.health_score == null ? (
              <>
                <div className="text-lg font-semibold">{t("audit.insufficient")}</div>
                <div className="text-2xs text-fg-muted">{t("audit.insufficientBody", { pct })}</div>
              </>
            ) : (
              <>
                <div className={`text-2xl font-semibold tabular-nums ${scoreTone(run.health_score)}`} data-testid="health-score">
                  {run.health_score}
                  <span className="text-sm text-fg-faint"> / 100</span>
                </div>
                <div className="text-2xs text-fg-muted">{t("audit.coverage", { pct })}</div>
              </>
            )}
            <div className="mt-1 max-w-56 text-2xs text-fg-faint">{t("audit.healthNote")}</div>
          </div>
          <dl className="grid flex-1 grid-cols-2 gap-x-6 gap-y-1 text-xs md:grid-cols-4">
            {CATEGORIES.map((c) => {
              const v = run.category_scores[c] ?? null;
              return (
                <div key={c} className="flex items-baseline justify-between gap-2 border-b border-border py-1">
                  <dt className="text-fg-muted">{t(`audit.categories.${c}`)}</dt>
                  <dd className={`tabular-nums ${v == null ? "text-fg-faint" : scoreTone(v)}`}>{v == null ? t("audit.notScored") : v}</dd>
                </div>
              );
            })}
          </dl>
        </div>
      </Panel>
    </>
  );
}

export function FindingRow({
  f,
  currency,
  busy,
  onDecide,
  onPropose,
  header,
}: {
  f: AuditFinding;
  currency: string | null;
  busy: boolean;
  onDecide: (s: FindingStatus | null) => void;
  /** Creates change drafts (Phase 5) for findings that have a safe action. */
  onPropose?: () => void;
  header?: React.ReactNode;
}) {
  const { t } = useTranslation();
  const fmt = useFormatters(currency);
  const { locale } = fmt;
  const values = formatEvidence(f.evidence, currency, locale, t);
  const key = `audit.rules.${f.rule_id}`;
  return (
    <div className="grid gap-1 px-4 py-3 text-xs" data-testid="finding">
      {header}
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={severityTone[f.severity]}>{t(`audit.severity.${f.severity}`)}</Badge>
        <span className="font-medium">{t(`${key}.title`, { defaultValue: f.rule_id })}</span>
        <span className="text-2xs text-fg-faint">
          {f.rule_id} · {t(`audit.categories.${f.category}`, { defaultValue: f.category })} · {t("audit.confidence", { pct: Math.round(f.confidence * 100) })}
        </span>
      </div>
      <div className="text-fg-muted">
        <span className="text-fg-faint">{t(`audit.entity.${f.entity_type}`, { defaultValue: f.entity_type })}: </span>
        <span className="text-fg">{f.entity_type === "device" ? t(`audit.device.${f.entity_label}`, { defaultValue: f.entity_label }) : f.entity_label}</span>
      </div>
      <div>{t(`${key}.body`, { ...values, interpolation: { escapeValue: false } })}</div>
      <div className="text-fg-muted">
        <span className="font-medium">{t("audit.action")}: </span>
        {t(`${key}.action`, { defaultValue: "" })}
      </div>
      {f.impact_high_micros != null ? (
        <div className="text-fg-muted" title={t("audit.impactNote")}>
          {t("audit.impact", { low: fmt.money(f.impact_low_micros), high: fmt.money(f.impact_high_micros) })}
          <span className="text-fg-faint"> · {t("audit.impactNote")}</span>
        </div>
      ) : null}
      <div className="mt-1 flex flex-wrap items-center gap-2">
        {onPropose && isProposable(f) ? (
          <Button size="sm" variant="primary" disabled={busy} onClick={onPropose} title={t("audit.proposeNote")}>
            <FilePlus2 /> {t("audit.propose")}
          </Button>
        ) : null}
        {f.state == null ? (
          <>
            <Button size="sm" disabled={busy} onClick={() => onDecide("accepted")}>
              <Check /> {t("audit.accept")}
            </Button>
            <Button size="sm" disabled={busy} onClick={() => onDecide("rejected")}>
              <X /> {t("audit.reject")}
            </Button>
            <Button size="sm" disabled={busy} onClick={() => onDecide("snoozed")}>
              <Clock /> {t("audit.snooze")}
            </Button>
          </>
        ) : (
          <>
            <span className="text-2xs text-fg-muted">
              {f.state === "accepted"
                ? t("audit.acceptedNote")
                : f.state === "rejected"
                  ? t("audit.rejectedNote")
                  : t("audit.snoozedUntil", { at: f.snooze_until ? formatDateTime(f.snooze_until, locale) : "—" })}
            </span>
            <Button size="sm" disabled={busy} onClick={() => onDecide(null)}>
              <RotateCcw /> {t("audit.reopen")}
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
