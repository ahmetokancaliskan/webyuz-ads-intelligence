import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileText, Loader2, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { isoDaysAgo } from "@/components/reports/ReportScope";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useClients } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { Client, ReportExport, ReportFormat } from "@/lib/schemas";
import { formatBytes, formatDateTime } from "@/lib/utils";

const FORMATS: ReportFormat[] = ["pdf", "xlsx", "csv"];

/** Clients that can be reported: active, with a linked Ads account. */
export function reportableClients(clients: Client[]): Client[] {
  return clients.filter((c) => !c.archived && c.profile?.ads_account_id);
}

/** Save a blob through a temporary object URL; the URL is revoked right after. */
export function saveBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

const errKey = (code: string) => `reportsPage.errors.${code.replace(/[^A-Za-z0-9_]/g, "_")}`;

export function ReportsPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const clients = useClients({});
  const options = useMemo(() => reportableClients(clients.data?.items ?? []), [clients.data]);
  const [clientId, setClientId] = useState("");
  const [from, setFrom] = useState(() => isoDaysAgo(30));
  const [to, setTo] = useState(() => isoDaysAgo(1));
  const [language, setLanguage] = useState<"tr" | "en">(i18n.language === "en" ? "en" : "tr");
  const [format, setFormat] = useState<ReportFormat>("pdf");
  const selected = options.find((c) => c.id === clientId) ?? options[0];
  const id = selected?.id ?? "";

  const fail = (e: unknown) =>
    toast(e instanceof ApiError ? t(errKey(e.code), { defaultValue: e.message }) : t("common.unknownError"), "danger");

  const list = useQuery({ queryKey: qk.reportExports(id), queryFn: () => api.reportExports(id), enabled: Boolean(id) });
  const create = useMutation({
    mutationFn: () => api.createReportExport({ client_id: id, date_from: from, date_to: to, language, format }),
    onSuccess: async (r) => {
      await qc.invalidateQueries({ queryKey: qk.reportExports(r.client_id) });
      toast(t("reportsPage.created", { name: r.file_name }), "success");
    },
    onError: fail,
  });
  const save = useMutation({
    mutationFn: async (r: ReportExport) => saveBlob(await api.reportExportFile(r.id), r.file_name),
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (r: ReportExport) => api.deleteReportExport(r.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.reportExports(id) }),
    onError: fail,
  });

  if (clients.isLoading)
    return (
      <>
        <PageHeader title={t("reportsPage.title")} />
        <div className="px-6">
          <Skeleton className="h-24 w-full" />
        </div>
      </>
    );
  if (!options.length)
    return (
      <>
        <PageHeader title={t("reportsPage.title")} subtitle={t("reportsPage.subtitle")} />
        <div className="px-6">
          <Panel>
            <EmptyState
              icon={<FileText />}
              title={t("reportsPage.noClients")}
              body={t("reportsPage.noClientsBody")}
              action={
                <Link to="/clients" className="text-xs text-accent hover:underline">
                  {t("nav.clients")}
                </Link>
              }
            />
          </Panel>
        </div>
      </>
    );

  const items = list.data ?? [];
  const invalid = !from || !to || to < from;

  return (
    <>
      <PageHeader
        title={t("reportsPage.title")}
        subtitle={t("reportsPage.subtitle")}
        actions={
          <Select aria-label={t("reportsPage.client")} value={id} onChange={(e) => setClientId(e.target.value)} className="w-56">
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        }
      />
      <div className="space-y-4 px-6 pb-6">
        <Panel title={t("reportsPage.new")}>
          <div className="flex flex-wrap items-end gap-3 p-4 text-xs">
            <label className="flex flex-col gap-1">
              <span className="text-fg-muted">{t("reportsPage.from")}</span>
              <Input type="date" aria-label={t("reportsPage.from")} value={from} max={to} onChange={(e) => setFrom(e.target.value)} className="w-40" />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-fg-muted">{t("reportsPage.to")}</span>
              <Input type="date" aria-label={t("reportsPage.to")} value={to} min={from} onChange={(e) => setTo(e.target.value)} className="w-40" />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-fg-muted">{t("reportsPage.language")}</span>
              <Select aria-label={t("reportsPage.language")} value={language} onChange={(e) => setLanguage(e.target.value === "en" ? "en" : "tr")} className="w-32">
                <option value="tr">Türkçe</option>
                <option value="en">English</option>
              </Select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-fg-muted">{t("reportsPage.format")}</span>
              <Select aria-label={t("reportsPage.format")} value={format} onChange={(e) => setFormat(e.target.value as ReportFormat)} className="w-32">
                {FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {t(`reportsPage.formats.${f}`)}
                  </option>
                ))}
              </Select>
            </label>
            <Button variant="primary" disabled={invalid || create.isPending || !id} onClick={() => create.mutate()}>
              {create.isPending ? <Loader2 className="animate-spin" /> : <FileText />} {t("reportsPage.create")}
            </Button>
          </div>
          <p className="border-t border-border px-4 py-2 text-2xs text-fg-faint">{t("reportsPage.note")}</p>
        </Panel>

        <Panel title={t("reportsPage.list")}>
          {list.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-16 w-full" />
            </div>
          ) : list.isError ? (
            <ErrorState title={t("reportsPage.loadError")} onRetry={() => void list.refetch()} retryLabel={t("common.retry")} />
          ) : !items.length ? (
            <EmptyState icon={<FileText />} title={t("reportsPage.empty")} body={t("reportsPage.emptyBody")} />
          ) : (
            <table className="w-full text-xs">
              <thead className="text-left text-2xs text-fg-faint">
                <tr className="border-b border-border">
                  <th className="px-4 py-2 font-medium">{t("reportsPage.col.file")}</th>
                  <th className="px-2 py-2 font-medium">{t("reportsPage.col.period")}</th>
                  <th className="px-2 py-2 font-medium">{t("reportsPage.col.created")}</th>
                  <th className="px-2 py-2 text-right font-medium">{t("reportsPage.col.size")}</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id} className="border-b border-border last:border-0" data-testid="report-row">
                    <td className="px-4 py-2">
                      <div className="flex items-center gap-2">
                        <Badge tone="neutral">{r.format.toUpperCase()}</Badge>
                        <Badge tone="neutral">{r.language.toUpperCase()}</Badge>
                        <span className="font-mono text-2xs">{r.file_name}</span>
                        {!r.coverage_complete && (
                          <Badge tone="warning" title={t("reportsPage.partialNote")}>
                            {t("reportsPage.partial")}
                          </Badge>
                        )}
                      </div>
                    </td>
                    <td className="px-2 py-2 tabular-nums">
                      {r.date_from} – {r.date_to}
                    </td>
                    <td className="px-2 py-2">{formatDateTime(r.created_at, locale)}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{formatBytes(r.bytes)}</td>
                    <td className="px-4 py-2">
                      <div className="flex justify-end gap-1">
                        <Button size="sm" disabled={save.isPending} onClick={() => save.mutate(r)}>
                          <Download /> {t("reportsPage.download")}
                        </Button>
                        <Button size="icon" variant="ghost" aria-label={t("reportsPage.delete")} title={t("reportsPage.delete")} disabled={remove.isPending} onClick={() => remove.mutate(r)}>
                          <Trash2 />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
