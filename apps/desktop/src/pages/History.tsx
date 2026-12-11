import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Loader2, RotateCcw, ShieldCheck, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Link } from "react-router";

import { ScopeActions, ScopeGate, scopeSubtitle, useFormatters, useReportScope } from "@/components/reports/ReportScope";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { Change, ChangeStatus, FindingStatus } from "@/lib/schemas";
import { formatDateTime } from "@/lib/utils";

type Step = "validate" | "apply" | "reject" | "revert";

const statusTone: Record<ChangeStatus, "success" | "warning" | "danger" | "accent" | "neutral"> = {
  draft: "neutral",
  validated: "accent",
  applying: "warning",
  applied: "success",
  failed: "danger",
  rejected: "neutral",
  reverted: "neutral",
  interrupted: "warning",
};

/** Error codes from the backend as user text; unknown codes are shown as they are. */
export function changeErrorText(code: string | null | undefined, t: TFunction): string {
  if (!code) return t("common.unknownError");
  return t(`changes.errors.${code.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: code });
}

/** Which steps a change allows now. Apply needs Assistant mode and an unexpired pre-check. */
export function allowedSteps(c: Change, assistantMode: boolean, now: Date): { steps: Step[]; expired: boolean } {
  const expired = c.status === "validated" && c.validation_expires_at != null && new Date(c.validation_expires_at) <= now;
  switch (c.status) {
    case "draft":
      return { steps: ["validate", "reject"], expired };
    case "validated":
      return { steps: [...(assistantMode && !expired ? (["apply"] as Step[]) : []), "validate", "reject"], expired };
    case "applied":
      return { steps: ["revert"], expired };
    default:
      return { steps: [], expired };
  }
}

function describeState(state: Record<string, unknown> | null, t: TFunction): string {
  if (!state) return "—";
  const parts: string[] = [];
  if (typeof state.status === "string") parts.push(state.status);
  if (typeof state.campaign_status === "string") parts.push(state.campaign_status);
  if (typeof state.negative_exists === "boolean") parts.push(state.negative_exists ? t("common.yes") : t("common.no"));
  return parts.join(" · ") || "—";
}

export function HistoryPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const scope = useReportScope();
  const accountId = scope.selected?.id ?? "";
  const list = useQuery({ queryKey: qk.changes(accountId), queryFn: () => api.changes(accountId), enabled: Boolean(scope.selected) });

  const step = useMutation({
    mutationFn: (v: { id: string; step: Step }) => api.changeAction(v.id, v.step),
    onSuccess: (c, v) => {
      void qc.invalidateQueries({ queryKey: ["changes"] });
      if (v.step === "validate")
        toast(c.status === "validated" ? t("changes.validated") : t("changes.validationFailed", { reason: changeErrorText(c.error_code, t) }), c.status === "validated" ? "success" : "danger");
      else if (v.step === "apply") {
        void qc.invalidateQueries({ queryKey: ["reports"] });
        toast(c.status === "applied" ? t("changes.applied") : t("changes.applyFailed", { reason: changeErrorText(c.error_code, t) }), c.status === "applied" ? "success" : "danger");
      } else if (v.step === "revert") toast(t("changes.revertCreated"), "success");
    },
    onError: (e) => {
      void qc.invalidateQueries({ queryKey: ["changes"] });
      toast(e instanceof ApiError ? changeErrorText(e.code, t) : t("common.unknownError"), "danger");
    },
  });

  async function run(c: Change, s: Step) {
    if (s === "apply") {
      const ok = await confirmDialog({
        title: t("changes.confirmTitle"),
        body: t("changes.confirmBody", { action: t(`changes.action.${c.action}`), label: c.label }),
        confirmLabel: t("changes.apply"),
        cancelLabel: t("common.cancel"),
        danger: true,
      });
      if (!ok) return;
    }
    if (s === "revert") {
      const ok = await confirmDialog({
        title: t("changes.confirmRevertTitle"),
        body: t("changes.confirmRevertBody"),
        confirmLabel: t("changes.revert"),
        cancelLabel: t("common.cancel"),
      });
      if (!ok) return;
    }
    step.mutate({ id: c.id, step: s });
  }

  if (!scope.ready) return <ScopeGate scope={scope} title={t("changes.title")} subtitle={t("changes.subtitle")} />;
  const data = list.data;

  return (
    <>
      <PageHeader title={t("changes.title")} subtitle={scopeSubtitle(scope, t("changes.subtitle"))} actions={<ScopeActions scope={scope} showRange={false} />} />
      <div className="grid gap-4 px-6 pb-8">
        <p className="flex items-start gap-1.5 text-2xs text-fg-faint">
          <ShieldCheck className="mt-px size-3 shrink-0" /> {t("changes.safety")}
        </p>
        {data && !data.assistant_mode ? (
          <div role="status" className="flex flex-wrap items-center gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-xs">
            <AlertTriangle className="size-3.5 text-warning" />
            {t("changes.auditModeBanner")}
            <Link to="/settings" className="text-accent underline-offset-2 hover:underline">
              {t("changes.openSettings")}
            </Link>
          </div>
        ) : null}
        {list.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : list.isError || !data ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void list.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : !data.items.length ? (
          <Panel>
            <EmptyState title={t("changes.empty")} body={t("changes.emptyBody")} />
          </Panel>
        ) : (
          <Panel title={t("changes.title")} actions={<Badge>{data.items.length}</Badge>}>
            <div className="divide-y divide-border">
              {data.items.map((c) => (
                <ChangeRow key={c.id} c={c} assistantMode={data.assistant_mode} busy={step.isPending} onStep={(s) => void run(c, s)} />
              ))}
            </div>
          </Panel>
        )}
      </div>
    </>
  );
}

export function ChangeRow({ c, assistantMode, busy, onStep, now = new Date() }: { c: Change; assistantMode: boolean; busy: boolean; onStep: (s: Step) => void; now?: Date }) {
  const { t } = useTranslation();
  const { locale } = useFormatters(null);
  const { steps, expired } = allowedSteps(c, assistantMode, now);
  const ops = c.events.reduce((n, e) => n + e.operations, 0);
  const match = typeof c.params.match_type === "string" ? c.params.match_type : null;
  const icon = { validate: <Check />, apply: <Check />, reject: <X />, revert: <RotateCcw /> };
  return (
    <div className="grid gap-1 px-4 py-3 text-xs" data-testid="change">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={statusTone[c.status]}>{t(`changes.status.${c.status}`)}</Badge>
        <span className="font-medium">{t(`changes.action.${c.action}`)}</span>
        {c.revert_of_id ? <Badge>{t("changes.undoOf")}</Badge> : null}
        {c.origin === "autopilot" ? <Badge tone="accent">{t("changes.byAutopilot")}</Badge> : null}
        <Badge tone={c.risk === "low" ? "neutral" : "warning"}>{t(`changes.risk.${c.risk}`)}</Badge>
      </div>
      <div>
        {c.label}
        {match && c.action.endsWith("negative") ? <span className="text-fg-muted"> · {t(`changes.match.${match}`, { defaultValue: match })}</span> : null}
      </div>
      <div className="text-2xs text-fg-faint">
        {t("changes.created")}: {formatDateTime(c.created_at, locale)}
        {c.applied_at ? ` · ${t("changes.appliedAt")}: ${formatDateTime(c.applied_at, locale)}` : ""}
        {ops ? ` · ${t("changes.ops", { n: ops })}` : ""}
      </div>
      {c.before ? (
        <div className="text-fg-muted">
          {t("changes.before")}: {describeState(c.before, t)}
          {c.after ? ` → ${t("changes.after")}: ${describeState(c.after, t)}` : ""}
        </div>
      ) : null}
      {c.error_code ? <div className="text-danger">{changeErrorText(c.error_code, t)}</div> : null}
      {c.status === "interrupted" ? <div className="text-warning">{t("changes.interruptedNote")}</div> : null}
      {c.status === "validated" ? (
        <div className="text-2xs text-fg-muted">
          {expired ? t("changes.expired") : c.validation_expires_at ? t("changes.validUntil", { at: formatDateTime(c.validation_expires_at, locale) }) : null}
        </div>
      ) : null}
      {c.status === "draft" ? <div className="text-2xs text-fg-faint">{t("changes.validateNote")}</div> : null}
      {steps.length ? (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {steps.map((s) => (
            <Button key={s} size="sm" variant={s === "apply" ? "primary" : undefined} disabled={busy} onClick={() => onStep(s)}>
              {busy ? <Loader2 className="animate-spin" /> : icon[s]} {t(`changes.${s}`)}
            </Button>
          ))}
        </div>
      ) : null}
      {c.events.length ? (
        <details className="text-2xs text-fg-muted">
          <summary className="cursor-pointer">{t("changes.events")}</summary>
          <ul className="mt-1 grid gap-0.5 pl-4">
            {c.events.map((e, i) => (
              <li key={i}>
                {formatDateTime(e.occurred_at, locale)} · {t(`changes.event.${e.event}`, { defaultValue: e.event })}
                {typeof e.details.code === "string" ? ` · ${changeErrorText(e.details.code, t)}` : ""}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

/** Rules whose findings can become a change draft (backend: services/changes.py). */
const NEGATIVE_RULES = new Set(["ST-001", "ST-002", "ST-003", "ST-006", "ST-008"]);
const PAUSE_RULES = new Set(["KW-001", "KW-014"]);

export function isProposable(f: { rule_id: string; entity_type: string; state?: FindingStatus | null }): boolean {
  if (f.state === "rejected" || f.state === "snoozed") return false;
  return (NEGATIVE_RULES.has(f.rule_id) && f.entity_type === "search_term") || (PAUSE_RULES.has(f.rule_id) && f.entity_type === "keyword");
}

/** Creates drafts from a finding; nothing is sent to Google. */
export function useProposeChange() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { accountId: string; fingerprint: string }) => api.proposeFromFinding(v.accountId, v.fingerprint),
    onSuccess: (rows) => {
      void qc.invalidateQueries({ queryKey: ["changes"] });
      toast(t("audit.proposed", { n: rows.length }), "success");
    },
    onError: (e) => toast(e instanceof ApiError ? changeErrorText(e.code, t) : t("common.unknownError"), "danger"),
  });
}
