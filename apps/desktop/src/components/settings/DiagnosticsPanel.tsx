import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Copy, Loader2, MinusCircle, Play, XCircle } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Select, Textarea } from "@/components/ui/input";
import { Badge, Panel } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useAdsAccounts } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { Diagnostic, DiagnosticCheck } from "@/lib/schemas";
import { formatCustomerId } from "@/lib/utils";

/**
 * Live API diagnostics (ADR-032): runs every read the app makes once, against the
 * user's real account, and shows what Google / Meta answered. Read-only.
 */
export function DiagnosticsPanel() {
  const { t } = useTranslation();
  return (
    <div className="max-w-4xl space-y-4">
      <p className="text-2xs leading-relaxed text-fg-muted">{t("settings.diag.body")}</p>
      <GoogleDiagnostics />
      <MetaDiagnostics />
    </div>
  );
}

function errorText(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.message : fallback;
}

function GoogleDiagnostics() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const accounts = useAdsAccounts();
  const [accountId, setAccountId] = useState("");
  const run = useMutation({
    mutationFn: api.diagnoseGoogle,
    // The run spends operations from the daily budget.
    onSettled: () => qc.invalidateQueries({ queryKey: qk.syncUsage }),
  });
  const items = (accounts.data ?? []).filter((a) => !a.is_manager);
  return (
    <Panel title={t("settings.diag.googleTitle")}>
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3 text-xs">
        <Select className="w-72" value={accountId} aria-label={t("settings.diag.account")} onChange={(e) => setAccountId(e.target.value)}>
          <option value="">{t("settings.diag.pickAccount")}</option>
          {items.map((a) => (
            <option key={a.id} value={a.id}>
              {formatCustomerId(a.customer_id)} {a.descriptive_name ?? ""}
            </option>
          ))}
        </Select>
        <Button size="sm" disabled={!accountId || run.isPending} onClick={() => run.mutate(accountId)}>
          {run.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
          {t("settings.diag.run")}
        </Button>
        <span className="text-2xs text-fg-faint">{t("settings.diag.googleCost")}</span>
      </div>
      {items.length === 0 && accounts.data ? <p className="px-4 py-3 text-xs text-fg-muted">{t("settings.diag.noGoogleAccounts")}</p> : null}
      {run.error ? <p className="px-4 py-3 text-xs text-danger">{errorText(run.error, t("common.unknownError"))}</p> : null}
      {run.data ? <Result report={run.data} /> : null}
    </Panel>
  );
}

function MetaDiagnostics() {
  const { t } = useTranslation();
  const status = useQuery({ queryKey: qk.metaStatus, queryFn: api.metaStatus });
  const configured = Boolean(status.data?.token_configured);
  const accounts = useQuery({ queryKey: qk.metaAccounts, queryFn: api.metaAccounts, enabled: configured });
  const [accountId, setAccountId] = useState("");
  const run = useMutation({ mutationFn: api.diagnoseMeta });
  return (
    <Panel title={t("settings.diag.metaTitle")}>
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3 text-xs">
        <Select className="w-72" value={accountId} aria-label={t("settings.diag.metaAccount")} disabled={!configured} onChange={(e) => setAccountId(e.target.value)}>
          <option value="">{t("settings.diag.metaTokenOnly")}</option>
          {(accounts.data ?? []).map((a) => (
            <option key={a.id} value={a.id}>
              {a.account_id} {a.name ?? ""}
            </option>
          ))}
        </Select>
        <Button size="sm" disabled={!configured || run.isPending} onClick={() => run.mutate(accountId || null)}>
          {run.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
          {t("settings.diag.run")}
        </Button>
        {!configured && status.data ? <span className="text-2xs text-fg-faint">{t("settings.diag.metaNoToken")}</span> : null}
      </div>
      {run.error ? <p className="px-4 py-3 text-xs text-danger">{errorText(run.error, t("common.unknownError"))}</p> : null}
      {run.data ? <Result report={run.data} /> : null}
    </Panel>
  );
}

function StatusIcon({ status }: { status: DiagnosticCheck["status"] }) {
  if (status === "ok") return <CheckCircle2 className="size-3.5 text-success" />;
  if (status === "error") return <XCircle className="size-3.5 text-danger" />;
  return <MinusCircle className="size-3.5 text-fg-faint" />;
}

function Result({ report }: { report: Diagnostic }) {
  const { t } = useTranslation();
  const [showText, setShowText] = useState(false);
  const copy = () => {
    const done = () => toast(t("settings.diag.copied"), "success");
    if (!navigator.clipboard) {
      setShowText(true);
      return;
    }
    void navigator.clipboard.writeText(report.text).then(done, () => setShowText(true));
  };
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2.5 text-xs">
        <Badge tone={report.failed ? "danger" : "success"}>
          {report.failed ? t("settings.diag.summaryFailed", { ok: report.ok, failed: report.failed }) : t("settings.diag.summaryOk", { ok: report.ok })}
        </Badge>
        <span className="text-2xs text-fg-muted">
          {t("settings.diag.meta", { version: report.api_version, account: report.account_ref, day: report.day, ops: report.operations_used })}
        </span>
        <Button size="sm" variant="secondary" className="ml-auto" onClick={copy}>
          <Copy className="size-3.5" /> {t("settings.diag.copy")}
        </Button>
      </div>
      <table className="w-full text-xs">
        <thead className="text-left text-2xs text-fg-muted">
          <tr className="border-b border-border">
            <th className="px-4 py-1.5 font-medium">{t("settings.diag.colCheck")}</th>
            <th className="px-2 py-1.5 text-right font-medium">{t("settings.diag.colRows")}</th>
            <th className="px-2 py-1.5 font-medium">{t("settings.diag.colResult")}</th>
            <th className="px-4 py-1.5 text-right font-medium">{t("settings.diag.colMs")}</th>
          </tr>
        </thead>
        <tbody>
          {report.checks.map((c) => (
            <tr key={c.name} className="border-b border-border last:border-b-0 align-top">
              <td className="px-4 py-1.5">
                <span className="flex items-center gap-1.5">
                  <StatusIcon status={c.status} />
                  {t(`settings.diag.check.${c.name}`, { defaultValue: c.name })}
                </span>
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums">{c.rows ?? "—"}</td>
              <td className="px-2 py-1.5">
                {c.status === "ok" ? t("settings.diag.ok") : c.status === "skipped" ? t("settings.diag.skipped") : null}
                {c.code ? <code className="mr-1.5 font-mono text-2xs">{c.code}</code> : null}
                {c.detail ? <span className="break-words text-fg-muted">{c.detail}</span> : null}
              </td>
              <td className="px-4 py-1.5 text-right tabular-nums text-fg-muted">{c.ms}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {showText ? (
        <div className="border-t border-border px-4 py-3">
          <p className="mb-1.5 text-2xs text-fg-muted">{t("settings.diag.copyManual")}</p>
          <Textarea readOnly aria-label={t("settings.diag.reportText")} className="h-48 font-mono text-2xs" value={report.text} onFocus={(e) => e.target.select()} />
        </div>
      ) : null}
    </div>
  );
}
