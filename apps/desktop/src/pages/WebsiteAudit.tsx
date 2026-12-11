import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe, Loader2, Play } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useClients } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { Client, Measurement, PsiRun, SiteAudit, SiteFinding } from "@/lib/schemas";
import { formatCustomerId, formatDateTime } from "@/lib/utils";

const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;
const tone = { critical: "danger", high: "danger", medium: "warning", low: "neutral", info: "accent" } as const;
const FIELD_LABELS: Record<string, string> = {
  LARGEST_CONTENTFUL_PAINT_MS: "LCP",
  INTERACTION_TO_NEXT_PAINT: "INP",
  CUMULATIVE_LAYOUT_SHIFT_SCORE: "CLS",
  FIRST_CONTENTFUL_PAINT_MS: "FCP",
  EXPERIMENTAL_TIME_TO_FIRST_BYTE: "TTFB",
};

/** Clients that can be audited: a web site, or a linked Ads account (its landing pages). */
export function auditableClients(clients: Client[]): Client[] {
  return clients.filter((c) => !c.archived && (c.website || c.profile?.ads_account_id));
}

/** Evidence as display strings for the rule texts. */
export function siteEvidence(f: SiteFinding, t: TFunction, locale: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(f.evidence)) {
    if (v == null || v === "") out[k] = "—";
    else if (typeof v === "boolean") out[k] = v ? t("common.yes") : t("common.no");
    else if (typeof v === "number") out[k] = v.toLocaleString(locale);
    else if (k === "metrics") out[k] = String(v).split(", ").map((m) => FIELD_LABELS[m] ?? m).join(", ");
    else if (k === "error") out[k] = t(`site.errors.${String(v).replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: String(v) });
    else out[k] = String(v);
  }
  return out;
}

/** CLS percentile is reported ×100 by the API (e.g. 5 → 0.05). */
export function fieldValue(metric: string, p75: number | null, locale: string): string {
  if (p75 == null) return "—";
  if (metric === "CUMULATIVE_LAYOUT_SHIFT_SCORE") return (p75 / 100).toLocaleString(locale, { maximumFractionDigits: 2 });
  return `${p75.toLocaleString(locale)} ms`;
}

export function WebsiteAuditPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const clients = useClients({});
  const options = useMemo(() => auditableClients(clients.data?.items ?? []), [clients.data]);
  const [clientId, setClientId] = useState("");
  const [withPsi, setWithPsi] = useState(true);
  const [withMeasurement, setWithMeasurement] = useState(true);
  const selected = options.find((c) => c.id === clientId) ?? options[0];
  const id = selected?.id ?? "";

  const latest = useQuery({
    queryKey: qk.siteAuditLatest(id),
    queryFn: () => api.latestSiteAudit(id),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running") ? 2000 : false),
  });
  const start = useMutation({
    mutationFn: () => api.startSiteAudit(id, withPsi, withMeasurement),
    onSuccess: (a) => qc.setQueryData(qk.siteAuditLatest(a.client_id), a),
    onError: (e) => toast(e instanceof ApiError ? t(`site.errors.${e.code.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: e.message }) : t("common.unknownError"), "danger"),
  });

  const a = latest.data;
  const running = a != null && (a.status === "queued" || a.status === "running");

  if (clients.isLoading) return <><PageHeader title={t("site.title")} /><div className="px-6"><Skeleton className="h-24 w-full" /></div></>;
  if (!options.length)
    return (
      <>
        <PageHeader title={t("site.title")} subtitle={t("site.subtitle")} />
        <div className="px-6">
          <Panel>
            <EmptyState icon={<Globe />} title={t("site.noClients")} body={t("site.noClientsBody")} action={<Link to="/clients" className="text-xs text-accent hover:underline">{t("nav.clients")}</Link>} />
          </Panel>
        </div>
      </>
    );

  return (
    <>
      <PageHeader
        title={t("site.title")}
        subtitle={selected ? `${selected.name}${selected.website ? ` · ${selected.website}` : ""}` : t("site.subtitle")}
        actions={
          <div className="flex items-center gap-3">
            <Select aria-label={t("site.client")} value={id} onChange={(e) => setClientId(e.target.value)} className="w-56">
              {options.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
            <label className="flex items-center gap-1.5 text-xs" title={t("site.psiNote")}>
              <input type="checkbox" checked={withPsi} onChange={(e) => setWithPsi(e.target.checked)} aria-label={t("site.withPsi")} />
              {t("site.withPsi")}
            </label>
            <label className="flex items-center gap-1.5 text-xs" title={t("site.msr.note")}>
              <input type="checkbox" checked={withMeasurement} onChange={(e) => setWithMeasurement(e.target.checked)} aria-label={t("site.withMeasurement")} />
              {t("site.withMeasurement")}
            </label>
            <Button variant="primary" disabled={running || start.isPending || !id} onClick={() => start.mutate()}>
              {running || start.isPending ? <Loader2 className="animate-spin" /> : <Play />} {running ? t("site.running") : a ? t("site.rerun") : t("site.run")}
            </Button>
          </div>
        }
      />
      <div className="grid gap-4 px-6 pb-8">
        <p className="text-2xs text-fg-faint">{t("site.how")}</p>
        {latest.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : latest.isError ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void latest.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : !a ? (
          <Panel>
            <EmptyState icon={<Globe />} title={t("site.never")} body={t("site.neverBody")} />
          </Panel>
        ) : running ? (
          <Panel>
            <div className="flex items-center gap-2 p-4 text-xs text-fg-muted" role="status">
              <Loader2 className="size-3.5 animate-spin" /> {t("site.inProgress")}
            </div>
          </Panel>
        ) : a.status === "failed" ? (
          <Panel>
            <ErrorState title={t("site.failed")} body={t(`site.errors.${(a.error_code ?? "").replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: a.error_code ?? "" })} />
          </Panel>
        ) : (
          <AuditResult a={a} locale={locale} />
        )}
      </div>
    </>
  );
}

export function AuditResult({ a, locale }: { a: SiteAudit; locale: string }) {
  const { t } = useTranslation();
  return (
    <>
      <div className="text-2xs text-fg-faint">
        {t("site.meta", { pages: a.pages.length, requests: a.requests, at: a.finished_at ? formatDateTime(a.finished_at, locale) : "—" })}
      </div>
      <Panel title={t("site.findings")} actions={<Badge>{a.findings.length}</Badge>}>
        {!a.findings.length ? (
          <EmptyState title={t("site.noFindings")} />
        ) : (
          <div className="divide-y divide-border">
            {SEVERITIES.flatMap((s) => a.findings.filter((f) => f.severity === s)).map((f, i) => {
              const key = `site.rules.${f.rule_id}`;
              const values = siteEvidence(f, t, locale);
              return (
                <div key={`${f.rule_id}|${f.url}|${i}`} className="grid gap-1 px-4 py-3 text-xs" data-testid="site-finding">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={tone[f.severity]}>{t(`audit.severity.${f.severity}`)}</Badge>
                    <span className="font-medium">{t(`${key}.title`, { defaultValue: f.rule_id })}</span>
                    <span className="text-2xs text-fg-faint">{f.rule_id}</span>
                  </div>
                  <div className="break-all text-fg-muted">{f.url}</div>
                  <div>{t(`${key}.body`, { ...values, interpolation: { escapeValue: false } })}</div>
                  <div className="text-fg-muted">
                    <span className="font-medium">{t("audit.action")}: </span>
                    {t(`${key}.action`, { defaultValue: "" })}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>
      {a.measurement ? <MeasurementPanel m={a.measurement} locale={locale} /> : null}
      {a.pagespeed ? <PageSpeedPanel ps={a.pagespeed} locale={locale} /> : null}
      <Panel title={t("site.pages")} actions={<Badge>{a.pages.length}</Badge>}>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-left text-2xs text-fg-faint">
              <tr className="border-b border-border">
                <th className="px-4 py-2 font-medium">{t("site.col.url")}</th>
                <th className="px-2 py-2 font-medium">{t("site.col.source")}</th>
                <th className="px-2 py-2 font-medium">{t("site.col.status")}</th>
                <th className="px-2 py-2 text-right font-medium">{t("site.col.time")}</th>
                <th className="px-4 py-2 font-medium">{t("site.col.tags")}</th>
              </tr>
            </thead>
            <tbody>
              {a.pages.map((p, i) => {
                const tags = p.facts ? [...p.facts.gtm_ids, ...p.facts.ads_ids, ...p.facts.ga4_ids] : [];
                return (
                  <tr key={i} className="border-b border-border last:border-b-0">
                    <td className="max-w-md truncate px-4 py-1.5" title={p.final_url}>
                      {p.url}
                    </td>
                    <td className="px-2 py-1.5 text-fg-muted">{p.is_home ? t("site.home") : t(`site.source.${p.source}`)}</td>
                    <td className="px-2 py-1.5 tabular-nums">
                      {p.error_code ? (
                        <span className="text-danger">{t(`site.errors.${p.error_code.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: p.error_code })}</span>
                      ) : (
                        <span className={(p.status_code ?? 0) >= 400 ? "text-danger" : undefined}>{p.status_code}</span>
                      )}
                    </td>
                    <td className="px-2 py-1.5 text-right tabular-nums">{p.elapsed_ms.toLocaleString(locale)} ms</td>
                    <td className="px-4 py-1.5 font-mono text-2xs text-fg-muted">{tags.length ? tags.join(", ") : p.facts ? t("site.noTags") : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

function PageSpeedPanel({ ps, locale }: { ps: NonNullable<SiteAudit["pagespeed"]>; locale: string }) {
  const { t } = useTranslation();
  return (
    <Panel title={t("site.psi.title")} actions={<span className="text-2xs text-fg-faint">{ps.with_key ? t("site.psi.withKey") : t("site.psi.noKey")}</span>}>
      {ps.error ? (
        <div className="border-b border-border px-4 py-2 text-xs text-warning" role="status">
          {t(`site.errors.${ps.error.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: ps.error })}
        </div>
      ) : null}
      <div className="divide-y divide-border">
        {ps.pages.map((p) => (
          <div key={p.url} className="grid gap-2 px-4 py-3 text-xs">
            <div className="break-all font-medium">{p.url}</div>
            <div className="grid gap-3 md:grid-cols-2">
              {(["mobile", "desktop"] as const).map((s) => {
                const run = p[s];
                const err = p[`${s}_error`];
                if (run) return <PsiRunView key={s} label={t(`site.psi.${s}`)} run={run} locale={locale} />;
                if (!err) return null;
                return (
                  <div key={s} className="text-fg-muted">
                    {t(`site.psi.${s}`)}: {t(`site.errors.${err.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: err })}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function scoreTone(v: number | null | undefined): string {
  if (v == null) return "text-fg-faint";
  return v >= 90 ? "text-success" : v >= 50 ? "text-warning" : "text-danger";
}

export function PsiRunView({ label, run, locale }: { label: string; run: PsiRun; locale: string }) {
  const { t } = useTranslation();
  return (
    <div className="rounded-md border border-border p-3">
      <div className="mb-2 text-2xs font-medium text-fg-muted uppercase">{label}</div>
      <dl className="grid grid-cols-4 gap-2">
        {(["performance", "seo", "accessibility", "best_practices"] as const).map((k) => (
          <div key={k}>
            <dt className="text-2xs text-fg-faint">{t(`site.psi.score.${k}`)}</dt>
            <dd className={`text-base font-semibold tabular-nums ${scoreTone(run.scores[k])}`}>{run.scores[k] ?? "—"}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-2 text-2xs text-fg-muted">
        {t("site.psi.lab")}: LCP {run.lab.lcp_ms != null ? `${Math.round(run.lab.lcp_ms).toLocaleString(locale)} ms` : "—"} · TBT{" "}
        {run.lab.tbt_ms != null ? `${Math.round(run.lab.tbt_ms).toLocaleString(locale)} ms` : "—"} · CLS {run.lab.cls != null ? run.lab.cls.toLocaleString(locale, { maximumFractionDigits: 3 }) : "—"}
      </div>
      <div className="mt-1 text-2xs text-fg-muted">
        {run.field ? (
          <>
            {t("site.psi.field")}
            {run.field.origin_fallback ? ` (${t("site.psi.origin")})` : ""}:{" "}
            {Object.entries(run.field.metrics)
              .map(([m, v]) => `${FIELD_LABELS[m] ?? m} ${fieldValue(m, v.p75, locale)} ${t(`site.psi.cat.${v.category}`, { defaultValue: v.category })}`)
              .join(" · ")}
          </>
        ) : (
          t("site.psi.noField")
        )}
      </div>
    </div>
  );
}

const errText = (t: TFunction, code: string) => t(`site.errors.${code.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: code });

export function MeasurementPanel({ m, locale }: { m: Measurement; locale: string }) {
  const { t } = useTranslation();
  if (m.skipped)
    return (
      <Panel title={t("site.msr.title")}>
        <div className="px-4 py-3 text-xs text-fg-muted">{t(`site.msr.skipped.${m.skipped}`, { defaultValue: m.skipped })}</div>
      </Panel>
    );
  const num = (v: number) => v.toLocaleString(locale, { maximumFractionDigits: 1 });
  return (
    <Panel title={t("site.msr.title")} actions={<span className="text-2xs text-fg-faint">{t("site.msr.requests", { n: m.requests })}</span>}>
      <div className="grid gap-4 px-4 py-3 text-xs md:grid-cols-2">
        <section aria-label="GA4" className="grid content-start gap-2">
          <div className="font-medium">GA4 {m.ga4_property_id ?? "—"}</div>
          {!m.ga4_property_id ? (
            <div className="text-fg-muted">{t("site.msr.noGa4Id")}</div>
          ) : m.ga4_error ? (
            <div className="text-warning" role="status">{errText(t, m.ga4_error)}</div>
          ) : m.ga4 ? (
            <>
              <div className="text-2xs text-fg-faint">{t("site.msr.via", { email: m.ga4.via })}</div>
              <div>
                <span className="text-fg-muted">{t("site.msr.keyEvents")}: </span>
                {m.ga4.key_events.length ? m.ga4.key_events.map((k) => k.event_name).join(", ") : t("site.msr.none")}
              </div>
              <div>
                <span className="text-fg-muted">{t("site.msr.adsLinks")}: </span>
                {m.ga4.ads_links.length ? m.ga4.ads_links.map((l) => formatCustomerId(l.customer_id) + (l.manager ? " (MCC)" : "")).join(", ") : t("site.msr.none")}
              </div>
              <div className="text-fg-muted">
                {t("site.msr.trafficSummary", { sessions: num(m.ga4.traffic.sessions), keyEvents: num(m.ga4.traffic.key_events), cpc: num(m.ga4.traffic.google_cpc_sessions) })}
              </div>
              {m.ga4.traffic.rows.length ? (
                <table className="w-full text-2xs">
                  <thead className="text-left text-fg-faint">
                    <tr>
                      <th className="py-1 font-medium">{t("site.msr.col.source")}</th>
                      <th className="py-1 font-medium">{t("site.msr.col.campaign")}</th>
                      <th className="py-1 text-right font-medium">{t("site.msr.col.sessions")}</th>
                      <th className="py-1 text-right font-medium">{t("site.msr.col.keyEvents")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {m.ga4.traffic.rows.slice(0, 10).map((r, i) => (
                      <tr key={i} className="border-t border-border">
                        <td className="py-1">{r.source} / {r.medium}</td>
                        <td className="max-w-40 truncate py-1" title={r.campaign}>{r.campaign}</td>
                        <td className="py-1 text-right tabular-nums">{num(r.sessions)}</td>
                        <td className="py-1 text-right tabular-nums">{num(r.key_events)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : null}
            </>
          ) : null}
        </section>
        <section aria-label="Tag Manager" className="grid content-start gap-2">
          <div className="font-medium">Tag Manager {m.gtm_container_id ?? "—"}</div>
          {!m.gtm_container_id ? (
            <div className="text-fg-muted">{t("site.msr.noGtmId")}</div>
          ) : m.gtm_error && !m.gtm ? (
            <div className="text-warning" role="status">{errText(t, m.gtm_error)}</div>
          ) : m.gtm ? (
            <>
              <div className="text-2xs text-fg-faint">{t("site.msr.via", { email: m.gtm.via })}</div>
              {m.gtm.live ? (
                <>
                  <div className="text-fg-muted">
                    {t("site.msr.version", { id: m.gtm.live.version_id, tags: m.gtm.live.tags.length, triggers: m.gtm.live.triggers, variables: m.gtm.live.variables })}
                  </div>
                  <ul className="grid gap-0.5">
                    {m.gtm.live.tags.slice(0, 30).map((tag, i) => (
                      <li key={i} className="flex items-center gap-2">
                        <span className="truncate">{tag.name}</span>
                        <span className="font-mono text-2xs text-fg-faint">{t(`site.msr.tagType.${tag.type}`, { defaultValue: tag.type })}</span>
                        {tag.paused ? <Badge tone="warning">{t("site.msr.paused")}</Badge> : null}
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <div className="text-warning">{errText(t, "no_live_version")}</div>
              )}
            </>
          ) : null}
        </section>
      </div>
    </Panel>
  );
}
