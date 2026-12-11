import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { AuditInbox, FindingStatus, Severity } from "@/lib/schemas";
import { formatCustomerId, formatDateTime } from "@/lib/utils";
import { useUi } from "@/stores/ui";

import { FindingRow, type StateFilter } from "./AuditCenter";
import { useProposeChange } from "./History";

type Item = AuditInbox["items"][number];

export function filterInbox(items: Item[], severity: "" | Severity, accountId: string): Item[] {
  return items.filter((i) => (!severity || i.finding.severity === severity) && (!accountId || i.account_id === accountId));
}

/** Findings of every account's latest audit in one list, most severe first. */
export function RecommendationsPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const setReportAccountId = useUi((s) => s.setReportAccountId);
  const [status, setStatus] = useState<StateFilter>("open");
  const [severity, setSeverity] = useState<"" | Severity>("");
  const [accountId, setAccountId] = useState("");

  const inbox = useQuery({ queryKey: qk.auditInbox(status), queryFn: () => api.auditInbox(status) });
  const decide = useMutation({
    mutationFn: (v: { accountId: string; fingerprint: string; status: FindingStatus | null }) =>
      api.setFindingState(v.accountId, v.fingerprint, v.status, v.status === "snoozed" ? 30 : undefined),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["audit"] }),
    onError: () => toast(t("audit.stateFailed"), "danger"),
  });
  const propose = useProposeChange();

  const data = inbox.data;
  const accounts = useMemo(() => {
    const m = new Map<string, string>();
    for (const i of data?.items ?? []) m.set(i.account_id, i.account_name ?? formatCustomerId(i.customer_id));
    return [...m.entries()];
  }, [data]);
  const rows = useMemo(() => filterInbox(data?.items ?? [], severity, accountId), [data, severity, accountId]);

  return (
    <>
      <PageHeader title={t("recommendations.title")} subtitle={t("recommendations.subtitle")} />
      <div className="grid gap-4 px-6 pb-8">
        {inbox.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : inbox.isError || !data ? (
          <Panel>
            <ErrorState title={t("common.unknownError")} onRetry={() => void inbox.refetch()} retryLabel={t("common.retry")} />
          </Panel>
        ) : data.accounts_audited === 0 ? (
          <Panel>
            <EmptyState
              title={t("recommendations.noAudits")}
              body={t("recommendations.noAuditsBody")}
              action={
                <Button asChild size="sm" variant="primary">
                  <Link to="/audit">{t("recommendations.goAudit")}</Link>
                </Button>
              }
            />
          </Panel>
        ) : (
          <Panel
            title={t("recommendations.count", { n: data.accounts_audited })}
            actions={<Badge>{rows.length === data.total ? data.total : `${rows.length} / ${data.total}`}</Badge>}
          >
            <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2">
              <Select aria-label={t("audit.findings")} value={status} onChange={(e) => setStatus(e.target.value as StateFilter)} className="w-44">
                {(["open", "accepted", "rejected", "snoozed", "all"] as const).map((s) => (
                  <option key={s} value={s}>
                    {t(`audit.filter.${s}`)}
                  </option>
                ))}
              </Select>
              <Select aria-label={t("recommendations.severity")} value={severity} onChange={(e) => setSeverity(e.target.value as "" | Severity)} className="w-40">
                <option value="">{t("recommendations.allSeverities")}</option>
                {(["critical", "high", "medium", "low", "info"] as const).map((s) => (
                  <option key={s} value={s}>
                    {t(`audit.severity.${s}`)}
                  </option>
                ))}
              </Select>
              <Select aria-label={t("campaigns.account")} value={accountId} onChange={(e) => setAccountId(e.target.value)} className="w-56">
                <option value="">{t("recommendations.allAccounts")}</option>
                {accounts.map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </Select>
            </div>
            {data.total > data.items.length ? <div className="px-4 py-2 text-2xs text-fg-faint">{t("recommendations.truncated", { n: data.items.length })}</div> : null}
            {!rows.length ? (
              <EmptyState title={t("recommendations.empty")} />
            ) : (
              <div className="divide-y divide-border">
                {rows.map((i) => (
                  <FindingRow
                    key={`${i.account_id}|${i.finding.fingerprint}`}
                    f={i.finding}
                    currency={i.currency_code}
                    busy={decide.isPending || propose.isPending}
                    onDecide={(s) => decide.mutate({ accountId: i.account_id, fingerprint: i.finding.fingerprint, status: s })}
                    onPropose={() => propose.mutate({ accountId: i.account_id, fingerprint: i.finding.fingerprint })}
                    header={
                      <div className="flex flex-wrap items-center gap-2 text-2xs text-fg-faint">
                        <Link to="/audit" className="font-medium text-accent hover:underline" onClick={() => setReportAccountId(i.account_id)}>
                          {i.account_name ?? formatCustomerId(i.customer_id)}
                        </Link>
                        <span>{formatCustomerId(i.customer_id)}</span>
                        <span>{t("recommendations.auditedAt", { at: formatDateTime(i.audited_at, locale) })}</span>
                      </div>
                    }
                  />
                ))}
              </div>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}
