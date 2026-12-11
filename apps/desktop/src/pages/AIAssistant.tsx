import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Loader2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { ScopeActions, ScopeGate, scopeSubtitle, useReportScope } from "@/components/reports/ReportScope";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { Select, Textarea } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { AIAnalysis, AIStatus, ChatOut, ChatTurn, Level } from "@/lib/schemas";
import { formatDateTime, formatMicros } from "@/lib/utils";

const levelTone: Record<Level, "danger" | "warning" | "neutral"> = { high: "danger", medium: "warning", low: "neutral" };

/** Campaign aliases the model saw (K1, K2…) back to the real campaign names, locally. */
export function expandAliases(text: string, campaigns: Record<string, string>): string {
  return text.replace(/\bK(\d+)\b/g, (m) => campaigns[m] ?? m);
}

/** What blocks an analysis, in the order the user has to fix it; null when it can run. */
export function aiBlocker(s: AIStatus): "store" | "disabled" | "key" | null {
  if (!s.secure_store_available) return "store";
  if (!s.enabled) return "disabled";
  if (!s.key_configured) return "key";
  return null;
}

export function AIAssistantPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const usd = (v: number) => formatMicros(v, "USD", locale);
  const qc = useQueryClient();
  const scope = useReportScope();
  const accountId = scope.selected?.id ?? "";
  const [picked, setPicked] = useState<string | null>(null);

  const status = useQuery({ queryKey: qk.aiStatus, queryFn: api.aiStatus });
  const audit = useQuery({ queryKey: qk.auditLatest(accountId), queryFn: () => api.latestAudit(accountId), enabled: Boolean(accountId) });
  const preview = useQuery({ queryKey: qk.aiPreview(accountId), queryFn: () => api.aiPreview(accountId), enabled: Boolean(accountId && audit.data) });
  const history = useQuery({ queryKey: qk.aiHistory(accountId), queryFn: () => api.aiHistory(accountId), enabled: Boolean(accountId) });

  const analyze = useMutation({
    mutationFn: () => api.aiAnalyze(accountId),
    onSuccess: (r) => {
      setPicked(r.id);
      void qc.invalidateQueries({ queryKey: ["ai"] });
      if (r.status === "succeeded") toast(t("ai.done"), "success");
      else toast(t(`ai.errors.${r.error_code ?? "unknown"}`, { defaultValue: t("ai.errors.unknown") }), "danger");
    },
    onError: (e) => {
      const code = e instanceof ApiError ? e.code : "unknown";
      toast(t(`ai.errors.${code}`, { defaultValue: e instanceof ApiError ? e.message : t("common.unknownError") }), "danger");
    },
  });

  if (!scope.ready) return <ScopeGate scope={scope} title={t("ai.title")} subtitle={t("ai.subtitle")} />;

  const s = status.data;
  const blocker = s ? aiBlocker(s) : null;
  const p = preview.data;
  const items = history.data?.items ?? [];
  const shown = items.find((a) => a.id === picked) ?? items[0];
  const overBudget = p != null && p.worst_case_usd_micros > p.remaining_budget_usd_micros;

  const start = async () => {
    if (!p) return;
    const ok = await confirmDialog({
      title: t("ai.confirmTitle"),
      body: t("ai.confirmBody", { cost: usd(p.worst_case_usd_micros), left: usd(p.remaining_budget_usd_micros) }),
      confirmLabel: t("ai.analyze"),
      cancelLabel: t("common.cancel"),
    });
    if (ok) analyze.mutate();
  };

  return (
    <>
      <PageHeader
        title={t("ai.title")}
        subtitle={scopeSubtitle(scope, t("ai.subtitle"))}
        actions={
          <div className="flex items-center gap-2">
            <ScopeActions scope={scope} showRange={false} />
            <Button variant="primary" disabled={!p || blocker != null || overBudget || analyze.isPending} onClick={() => void start()}>
              {analyze.isPending ? <Loader2 className="animate-spin" /> : <Bot />} {analyze.isPending ? t("ai.analyzing") : t("ai.analyze")}
            </Button>
          </div>
        }
      />
      <div className="grid gap-4 px-6 pb-8">
        <p className="flex items-center gap-1.5 text-2xs text-fg-faint">
          <ShieldCheck className="size-3.5" /> {t("ai.readOnly")}
        </p>
        {!s ? (
          <Skeleton className="h-16 w-full" />
        ) : (
          <Panel title={t("ai.statusTitle")}>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-1.5 px-4 py-3 text-xs md:grid-cols-4">
              <div>
                <dt className="text-2xs text-fg-faint">{t("ai.model")}</dt>
                <dd className="font-mono text-2xs">{s.model}</dd>
              </div>
              <div>
                <dt className="text-2xs text-fg-faint">{t("ai.state")}</dt>
                <dd>{blocker ? <Badge tone="warning">{t(`ai.blocker.${blocker}`)}</Badge> : <Badge tone="success">{t("ai.ready")}</Badge>}</dd>
              </div>
              <div>
                <dt className="text-2xs text-fg-faint">{t("ai.monthSpend")}</dt>
                <dd className="tabular">
                  {usd(s.month_spent_usd_micros)} / {usd(s.monthly_budget_usd_micros)}
                </dd>
              </div>
              <div>
                <dt className="text-2xs text-fg-faint">{t("ai.monthCount")}</dt>
                <dd className="tabular">{s.month_analyses}</dd>
              </div>
            </dl>
            {blocker ? (
              <div className="border-t border-border px-4 py-2.5 text-2xs text-fg-muted">
                {t(`ai.blockerHelp.${blocker}`)}{" "}
                <Link className="text-accent underline" to="/settings?tab=ai">
                  {t("ai.openSettings")}
                </Link>
              </div>
            ) : null}
          </Panel>
        )}

        {audit.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : !audit.data ? (
          <Panel>
            <EmptyState
              title={t("ai.noAudit")}
              body={t("ai.noAuditBody")}
              action={
                <Button asChild size="sm" variant="primary">
                  <Link to="/audit">{t("ai.goAudit")}</Link>
                </Button>
              }
            />
          </Panel>
        ) : (
          <Panel title={t("ai.payloadTitle")}>
            {preview.isError ? (
              <ErrorState title={t("common.unknownError")} onRetry={() => void preview.refetch()} retryLabel={t("common.retry")} />
            ) : !p ? (
              <Skeleton className="m-4 h-10" />
            ) : (
              <div className="grid gap-2 px-4 py-3 text-xs">
                <p className="text-fg-muted">{t("ai.payloadBody")}</p>
                <p className="tabular">
                  {t("ai.estimate", {
                    tokens: p.estimated_input_tokens.toLocaleString(locale),
                    out: p.max_output_tokens.toLocaleString(locale),
                    cost: usd(p.worst_case_usd_micros),
                    at: formatDateTime(p.audited_at, locale),
                  })}
                </p>
                {overBudget ? <p className="text-danger">{t("ai.errors.ai_budget_exceeded")}</p> : null}
                <details>
                  <summary className="cursor-pointer text-fg-muted">{t("ai.showPayload")}</summary>
                  <pre className="mt-2 max-h-96 overflow-auto rounded-md border border-border bg-bg-subtle p-3 font-mono text-2xs whitespace-pre-wrap" data-selectable>
                    {p.system}
                    {"\n\n"}
                    {p.user}
                  </pre>
                </details>
              </div>
            )}
          </Panel>
        )}

        {audit.data && p && !blocker ? <ChatPanel key={accountId} accountId={accountId} usd={usd} contextTokens={p.estimated_input_tokens} /> : null}

        {items.length ? (
          <Panel
            title={t("ai.resultTitle")}
            actions={
              items.length > 1 ? (
                <Select aria-label={t("ai.history")} className="w-56" value={shown?.id ?? ""} onChange={(e) => setPicked(e.target.value)}>
                  {items.map((a) => (
                    <option key={a.id} value={a.id}>
                      {formatDateTime(a.created_at, locale)} · {t(`ai.status.${a.status}`)}
                    </option>
                  ))}
                </Select>
              ) : undefined
            }
          >
            {shown ? <AnalysisView a={shown} usd={usd} locale={locale} /> : null}
          </Panel>
        ) : null}
      </div>
    </>
  );
}

export function AnalysisView({ a, usd, locale }: { a: AIAnalysis; usd: (v: number) => string; locale: string }) {
  const { t } = useTranslation();
  const x = (text: string) => expandAliases(text, a.campaigns);
  const ref = (r: string) => {
    const f = a.findings[r];
    return f ? `${r} · ${t(`audit.rules.${f.rule_id}.title`, { defaultValue: f.rule_id })}${f.entity_label ? ` — ${f.entity_label}` : ""}` : r;
  };
  const meta = t("ai.meta", {
    at: formatDateTime(a.created_at, locale),
    model: a.model,
    tin: a.input_tokens.toLocaleString(locale),
    tout: a.output_tokens.toLocaleString(locale),
    cost: usd(a.cost_usd_micros),
  });
  if (a.status === "failed" || !a.analysis)
    return (
      <div className="grid gap-1 px-4 py-3 text-xs">
        <p className="text-danger">{t(`ai.errors.${a.error_code ?? "unknown"}`, { defaultValue: t("ai.errors.unknown") })}</p>
        <p className="text-2xs text-fg-faint">{meta}</p>
      </div>
    );
  const r = a.analysis;
  return (
    <div className="grid gap-4 px-4 py-3 text-xs" data-selectable>
      <p className="leading-relaxed">{x(r.summary)}</p>
      {r.priorities.length ? (
        <section>
          <h3 className="mb-1.5 text-2xs font-medium text-fg-faint uppercase">{t("ai.priorities")}</h3>
          <ol className="grid gap-2">
            {r.priorities.map((p, i) => (
              <li key={p.finding_ref} className="grid gap-0.5">
                <span className="font-medium">
                  {i + 1}. {ref(p.finding_ref)}
                </span>
                <span className="text-fg-muted">{x(p.why)}</span>
                <span className="flex gap-1.5">
                  <Badge tone={levelTone[p.expected_effect]}>{t("ai.effect", { v: t(`ai.level.${p.expected_effect}`) })}</Badge>
                  <Badge>{t("ai.effort", { v: t(`ai.level.${p.effort}`) })}</Badge>
                </span>
              </li>
            ))}
          </ol>
        </section>
      ) : null}
      {r.suggestions.length ? (
        <section>
          <h3 className="mb-1.5 text-2xs font-medium text-fg-faint uppercase">{t("ai.suggestions")}</h3>
          <ul className="grid gap-2">
            {r.suggestions.map((sg) => (
              <li key={sg.title} className="grid gap-0.5 rounded-md border border-border px-3 py-2">
                <span className="flex items-center gap-2 font-medium">
                  {x(sg.title)} <Badge tone={levelTone[sg.risk]}>{t("ai.risk", { v: t(`ai.level.${sg.risk}`) })}</Badge>
                </span>
                <span className="text-fg-muted">{x(sg.detail)}</span>
                {sg.related_findings.length ? <span className="text-2xs text-fg-faint">{sg.related_findings.map(ref).join(" · ")}</span> : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {r.data_gaps.length ? (
        <section>
          <h3 className="mb-1.5 text-2xs font-medium text-fg-faint uppercase">{t("ai.gaps")}</h3>
          <ul className="list-disc pl-4 text-fg-muted">
            {r.data_gaps.map((g) => (
              <li key={g}>{x(g)}</li>
            ))}
          </ul>
        </section>
      ) : null}
      <p className="text-2xs text-fg-faint">
        {meta}
        {a.dropped_refs ? ` · ${t("ai.dropped", { n: a.dropped_refs })}` : ""}
      </p>
    </div>
  );
}

/** Conversation length the backend accepts (turns, alternating, user first). */
export const MAX_CHAT_TURNS = 20;
/**
 * Upper bound of one chat answer in micro-USD, mirroring the backend check: the whole
 * account context priced as a cache write and 4,000 output tokens, at the highest
 * listed price ($5 / $25 per million tokens, a possible fallback model).
 */
export function chatWorstCaseMicros(contextTokens: number): number {
  return Math.ceil(contextTokens * 5 * 1.25) + 4_000 * 25;
}

type Turn = ChatTurn & { meta?: ChatOut };

export function ChatPanel({ accountId, usd, contextTokens }: { accountId: string; usd: (v: number) => string; contextTokens: number }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const send = useMutation({
    mutationFn: (messages: ChatTurn[]) => api.aiChat(accountId, messages),
    onSuccess: (r, messages) => {
      void qc.invalidateQueries({ queryKey: qk.aiStatus });
      if (r.status === "succeeded" && r.answer) {
        setTurns([...messages, { role: "assistant", content: r.answer, meta: r }]);
        setDraft("");
      } else toast(t(`ai.errors.${r.error_code ?? "unknown"}`, { defaultValue: t("ai.errors.unknown") }), "danger");
    },
    onError: (e) => toast(t(`ai.errors.${e instanceof ApiError ? e.code : "unknown"}`, { defaultValue: e instanceof ApiError ? e.message : t("common.unknownError") }), "danger"),
  });
  const full = turns.length + 1 > MAX_CHAT_TURNS;
  const submit = () => {
    const q = draft.trim();
    if (!q || send.isPending || full) return;
    send.mutate([...turns.map(({ role, content }) => ({ role, content })), { role: "user", content: q }]);
  };
  return (
    <Panel
      title={t("ai.chat.title")}
      actions={
        turns.length ? (
          <Button size="sm" variant="ghost" onClick={() => setTurns([])} disabled={send.isPending}>
            {t("ai.chat.clear")}
          </Button>
        ) : undefined
      }
    >
      <p className="border-b border-border px-4 py-2.5 text-2xs text-fg-muted">{t("ai.chat.body", { cost: usd(chatWorstCaseMicros(contextTokens)) })}</p>
      {turns.length ? (
        <ol className="grid gap-3 px-4 py-3 text-xs" data-selectable>
          {turns.map((turn, i) => (
            <li key={i} className="grid gap-0.5" data-testid={`chat-${turn.role}`}>
              <span className="text-2xs font-medium text-fg-faint">{turn.role === "user" ? t("ai.chat.you") : t("ai.chat.ai")}</span>
              <span className="whitespace-pre-wrap">{turn.meta ? expandAliases(turn.content, turn.meta.campaigns) : turn.content}</span>
              {turn.meta ? (
                <span className="text-2xs text-fg-faint">
                  {turn.meta.finding_refs
                    .map((r) => {
                      const f = turn.meta?.findings[r];
                      return f ? `${r} · ${t(`audit.rules.${f.rule_id}.title`, { defaultValue: f.rule_id })}` : r;
                    })
                    .join(" · ")}
                  {turn.meta.finding_refs.length ? " — " : ""}
                  {t("ai.chat.turnMeta", { cost: usd(turn.meta.cost_usd_micros), cached: turn.meta.cache_read_tokens })}
                </span>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
      <form
        className="flex items-end gap-2 border-t border-border px-4 py-3"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <Textarea
          aria-label={t("ai.chat.title")}
          className="min-h-16 flex-1"
          maxLength={4000}
          value={draft}
          placeholder={t("ai.chat.placeholder")}
          disabled={send.isPending || full}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <Button type="submit" variant="primary" disabled={!draft.trim() || send.isPending || full}>
          {send.isPending ? <Loader2 className="animate-spin" /> : null} {send.isPending ? t("ai.chat.sending") : t("ai.chat.send")}
        </Button>
      </form>
      {full ? <p className="px-4 pb-3 text-2xs text-warning">{t("ai.chat.limit")}</p> : null}
    </Panel>
  );
}
