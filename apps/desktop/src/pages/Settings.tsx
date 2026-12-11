import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, DatabaseBackup, ShieldCheck, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { AutopilotPanel } from "@/components/settings/AutopilotPanel";
import { DiagnosticsPanel } from "@/components/settings/DiagnosticsPanel";
import { ExportBackupButton, ImportBackupButton } from "@/components/settings/BackupTransfer";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { Input, Select } from "@/components/ui/input";
import { Badge, EmptyState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useBackups, useCredentials, usePatchSettings, useSettings, useSystemInfo } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import { operatingModes, type AppSettings, type CredentialKind } from "@/lib/schemas";
import { cn, formatBytes, formatDateTime } from "@/lib/utils";

const TABS = ["general", "google", "meta", "ai", "diagnostics", "data", "log", "about"] as const;

export function SettingsPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = TABS.includes(params.get("tab") as (typeof TABS)[number]) ? (params.get("tab") as string) : "general";
  return (
    <>
      <PageHeader title={t("settings.title")} />
      <Tabs.Root value={tab} onValueChange={(v) => setParams({ tab: v }, { replace: true })} className="px-6 pb-8">
        <Tabs.List className="mb-4 flex gap-4 border-b border-border">
          {TABS.map((id) => (
            <Tabs.Trigger
              key={id}
              value={id}
              className="-mb-px border-b-2 border-transparent pb-2 text-xs font-medium text-fg-muted hover:text-fg data-[state=active]:border-accent data-[state=active]:text-fg"
            >
              {t(`settings.tabs.${id}`)}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="general"><GeneralTab /><AutopilotPanel /></Tabs.Content>
        <Tabs.Content value="google"><GoogleTab /><SyncLimits /></Tabs.Content>
        <Tabs.Content value="meta"><MetaTab /></Tabs.Content>
        <Tabs.Content value="ai"><AITab /></Tabs.Content>
        <Tabs.Content value="diagnostics"><DiagnosticsPanel /></Tabs.Content>
        <Tabs.Content value="data"><DataTab /></Tabs.Content>
        <Tabs.Content value="log"><LogTab /></Tabs.Content>
        <Tabs.Content value="about"><AboutTab /></Tabs.Content>
      </Tabs.Root>
    </>
  );
}

function Row({ label, children, desc }: { label: string; desc?: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[220px_1fr] items-start gap-6 border-b border-border px-4 py-3 last:border-b-0">
      <div>
        <div className="text-xs font-medium">{label}</div>
        {desc ? <div className="mt-0.5 text-2xs text-fg-faint">{desc}</div> : null}
      </div>
      <div>{children}</div>
    </div>
  );
}

function GeneralTab() {
  const { t } = useTranslation();
  const s = useSettings();
  const patch = usePatchSettings();
  if (!s.data) return <Skeleton className="h-40 w-full" />;
  const set = (p: Partial<AppSettings>) => patch.mutate(p);
  const setMode = async (m: AppSettings["operating_mode"]) => {
    if (m === "assistant" || m === "autopilot") {
      const key = m === "assistant" ? "assistant" : "autopilot";
      const ok = await confirmDialog({
        title: t(`settings.${key}ConfirmTitle`),
        body: t(`settings.${key}ConfirmBody`),
        confirmLabel: t(`settings.${key}Confirm`),
        cancelLabel: t("common.cancel"),
        danger: true,
      });
      if (!ok) return;
    }
    set({ operating_mode: m });
  };
  return (
    <Panel className="max-w-3xl">
      <Row label={t("settings.language")}>
        <Select className="w-48" value={s.data.language} onChange={(e) => set({ language: e.target.value as AppSettings["language"] })}>
          <option value="tr">Türkçe</option>
          <option value="en">English</option>
        </Select>
      </Row>
      <Row label={t("settings.theme")}>
        <Segmented value={s.data.theme} options={(["system", "light", "dark"] as const).map((v) => [v, t(`settings.themes.${v}`)])} onChange={(v) => set({ theme: v })} />
      </Row>
      <Row label={t("settings.density")}>
        <Segmented value={s.data.table_density} options={(["compact", "comfortable"] as const).map((v) => [v, t(`settings.densities.${v}`)])} onChange={(v) => set({ table_density: v })} />
      </Row>
      <Row label={t("settings.mode")}>
        <div className="grid gap-2">
          {operatingModes.map((m) => {
            const active = s.data.operating_mode === m;
            return (
              <label
                key={m}
                className={cn(
                  "flex items-start gap-2.5 rounded-md border px-3 py-2",
                  active ? "border-accent bg-accent-soft/40" : "border-border",
                )}
              >
                <input type="radio" name="mode" className="mt-0.5 accent-[var(--accent)]" checked={active} onChange={() => void setMode(m)} />
                <span>
                  <span className="flex items-center gap-2 text-xs font-medium">
                    {t(`settings.modes.${m}`)}
                  </span>
                  <span className="mt-0.5 block text-2xs text-fg-muted">{t(`settings.modes.${m}Desc`)}</span>
                </span>
              </label>
            );
          })}
        </div>
      </Row>
    </Panel>
  );
}

function Segmented<T extends string>({ value, options, onChange }: { value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-md border border-border bg-bg-subtle p-0.5" role="radiogroup">
      {options.map(([v, label]) => (
        <button
          key={v}
          role="radio"
          aria-checked={value === v}
          onClick={() => onChange(v)}
          className={cn("h-6 rounded-sm px-3 text-xs", value === v ? "bg-surface text-fg shadow-[0_0_0_1px_var(--border)]" : "text-fg-muted hover:text-fg")}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

const CRED_LABELS: Record<CredentialKind, string> = {
  google_ads_developer_token: "google.req.developerToken",
  google_oauth_client_id: "google.req.clientId",
  google_oauth_client_secret: "google.req.clientSecret",
  anthropic_api_key: "settings.ai.key",
  pagespeed_api_key: "settings.pagespeedKey",
  meta_access_token: "settings.meta.token",
};

function GoogleTab() {
  const { t } = useTranslation();
  const creds = useCredentials();
  if (!creds.data) return <Skeleton className="h-40 w-full max-w-3xl" />;
  return (
    <Panel title={t("settings.credTitle")} className="max-w-3xl">
      {!creds.data.secure_store_available ? (
        <div className="flex items-start gap-2 border-b border-border bg-danger-soft px-4 py-3 text-xs text-danger" role="alert">
          <TriangleAlert className="mt-px size-3.5 shrink-0" /> {t("settings.credStoreMissing")}
        </div>
      ) : (
        <div className="flex items-center gap-2 border-b border-border px-4 py-2.5 text-2xs text-fg-muted">
          <ShieldCheck className="size-3.5 text-success" /> {t("settings.credBody")}
          <span className="ml-auto font-mono text-fg-faint">{creds.data.backend}</span>
        </div>
      )}
      {creds.data.items.filter((i) => i.kind.startsWith("google_") || i.kind === "pagespeed_api_key").map((i) => (
        <CredentialRow key={i.kind} kind={i.kind} configured={i.configured} updatedAt={i.updated_at} disabled={!creds.data.secure_store_available} />
      ))}
    </Panel>
  );
}

function MetaTab() {
  const { t } = useTranslation();
  const creds = useCredentials();
  const verify = useMutation({ mutationFn: api.metaVerify });
  if (!creds.data) return <Skeleton className="h-40 w-full max-w-3xl" />;
  const item = creds.data.items.find((i) => i.kind === "meta_access_token");
  return (
    <Panel title={t("settings.meta.title")} className="max-w-3xl">
      <div className="border-b border-border px-4 py-2.5 text-2xs leading-relaxed text-fg-muted">
        <p>{t("settings.meta.body")}</p>
        <ol className="mt-1.5 list-decimal space-y-0.5 pl-4">
          <li>{t("settings.meta.step1")}</li>
          <li>{t("settings.meta.step2")}</li>
          <li>{t("settings.meta.step3")}</li>
          <li>{t("settings.meta.step4")}</li>
        </ol>
      </div>
      {item ? <CredentialRow kind={item.kind} configured={item.configured} updatedAt={item.updated_at} disabled={!creds.data.secure_store_available} /> : null}
      <Row label={t("settings.meta.verify")} desc={t("settings.meta.verifyDesc")}>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Button size="sm" disabled={!item?.configured || verify.isPending} onClick={() => verify.mutate()}>
            {t("settings.meta.verifyButton")}
          </Button>
          {verify.data ? (
            <span className="flex items-center gap-1 text-success">
              <CheckCircle2 className="size-3.5" /> {t("settings.meta.verified", { name: verify.data.name ?? verify.data.id })}
            </span>
          ) : null}
          {verify.error ? <span className="text-danger">{verify.error instanceof ApiError ? verify.error.message : t("common.unknownError")}</span> : null}
        </div>
      </Row>
    </Panel>
  );
}

function AITab() {
  const { t } = useTranslation();
  const s = useSettings();
  const creds = useCredentials();
  const patch = usePatchSettings();
  if (!s.data || !creds.data) return <Skeleton className="h-40 w-full max-w-3xl" />;
  const key = creds.data.items.find((i) => i.kind === "anthropic_api_key");
  const saved = () => toast(t("settings.saved"), "success");
  return (
    <Panel title={t("settings.ai.title")} className="max-w-3xl">
      <p className="border-b border-border px-4 py-2.5 text-2xs leading-relaxed text-fg-muted">{t("settings.ai.body")}</p>
      <Row label={t("settings.ai.enabled")} desc={t("settings.ai.enabledDesc")}>
        <label className="flex items-center gap-2 text-xs">
          <input type="checkbox" checked={s.data.ai_enabled} aria-label={t("settings.ai.enabled")} onChange={(e) => patch.mutate({ ai_enabled: e.target.checked }, { onSuccess: saved })} />
          {s.data.ai_enabled ? t("settings.on") : t("settings.off")}
        </label>
      </Row>
      <Row label={t("settings.ai.budget")} desc={t("settings.ai.budgetDesc")}>
        <Input
          type="number"
          className="w-32"
          min={1}
          max={1000}
          defaultValue={s.data.ai_monthly_budget_usd}
          aria-label={t("settings.ai.budget")}
          onBlur={(e) => {
            const v = Number(e.target.value);
            if (!(Number.isInteger(v) && v >= 1 && v <= 1000)) toast(t("settings.rangeError", { min: 1, max: 1000 }), "danger");
            else if (v !== s.data.ai_monthly_budget_usd) patch.mutate({ ai_monthly_budget_usd: v }, { onSuccess: saved });
          }}
        />
      </Row>
      {key ? <CredentialRow kind={key.kind} configured={key.configured} updatedAt={key.updated_at} disabled={!creds.data.secure_store_available} /> : null}
    </Panel>
  );
}

function SyncLimits() {
  const { t } = useTranslation();
  const s = useSettings();
  const patch = usePatchSettings();
  if (!s.data) return null;
  const numberField = (key: "ads_daily_operation_budget" | "sync_backfill_days" | "auto_sync_interval_hours", min: number, max: number) => (
    <Input
      type="number"
      className="w-32"
      min={min}
      max={max}
      defaultValue={s.data[key]}
      aria-label={t(`settings.${key}`)}
      onBlur={(e) => {
        const v = Number(e.target.value);
        if (Number.isInteger(v) && v >= min && v <= max && v !== s.data[key]) patch.mutate({ [key]: v }, { onSuccess: () => toast(t("settings.saved"), "success") });
        else if (!(Number.isInteger(v) && v >= min && v <= max)) toast(t("settings.rangeError", { min, max }), "danger");
      }}
    />
  );
  return (
    <Panel title={t("settings.syncTitle")} className="mt-4 max-w-3xl">
      <Row label={t("settings.ads_daily_operation_budget")} desc={t("settings.budgetDesc")}>
        {numberField("ads_daily_operation_budget", 50, 1_000_000)}
      </Row>
      <Row label={t("settings.sync_backfill_days")} desc={t("settings.backfillDesc")}>
        {numberField("sync_backfill_days", 7, 90)}
      </Row>
      <Row label={t("settings.auto_sync_enabled")} desc={t("settings.autoSyncDesc")}>
        <label className="flex items-center gap-2 text-xs">
          <input
            type="checkbox"
            checked={s.data.auto_sync_enabled}
            aria-label={t("settings.auto_sync_enabled")}
            onChange={(e) => patch.mutate({ auto_sync_enabled: e.target.checked }, { onSuccess: () => toast(t("settings.saved"), "success") })}
          />
          {s.data.auto_sync_enabled ? t("settings.on") : t("settings.off")}
        </label>
      </Row>
      <Row label={t("settings.auto_sync_interval_hours")} desc={t("settings.intervalDesc")}>
        {numberField("auto_sync_interval_hours", 6, 168)}
      </Row>
    </Panel>
  );
}

function CredentialRow({ kind, configured, updatedAt, disabled }: { kind: CredentialKind; configured: boolean; updatedAt: string | null; disabled: boolean }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => api.setCredential(kind, value),
    onSuccess: () => {
      setValue("");
      setError(null);
      toast(t("settings.saved"), "success");
      void qc.invalidateQueries({ queryKey: qk.credentials });
    },
    onError: (e) => setError(e instanceof ApiError && e.code === "invalid_credential_format" ? t("settings.credInvalid") : e instanceof ApiError ? e.message : t("common.unknownError")),
  });
  const del = useMutation({
    mutationFn: () => api.deleteCredential(kind),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.credentials }),
  });
  return (
    <Row label={t(CRED_LABELS[kind] as "google.req.developerToken")} desc={configured && updatedAt ? formatDateTime(updatedAt, i18n.language === "en" ? "en-GB" : "tr-TR") : undefined}>
      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) save.mutate();
        }}
      >
        <Badge tone={configured ? "success" : "warning"} className="w-14 justify-center">
          {configured ? t("common.configured") : t("common.notConfigured")}
        </Badge>
        <Input
          type="password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("settings.credPlaceholder")}
          disabled={disabled}
          aria-invalid={!!error}
          aria-label={t(CRED_LABELS[kind] as "google.req.developerToken")}
          className="font-mono"
          maxLength={2048}
        />
        <Button type="submit" size="sm" disabled={disabled || !value.trim() || save.isPending}>
          {configured ? t("common.replace") : t("common.save")}
        </Button>
        {configured ? (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={disabled}
            onClick={async () => {
              if (await confirmDialog({ title: t("common.remove"), body: t("settings.credRemoveConfirm"), confirmLabel: t("common.remove"), cancelLabel: t("common.cancel"), danger: true })) del.mutate();
            }}
          >
            {t("common.remove")}
          </Button>
        ) : null}
      </form>
      {error ? <p className="mt-1 text-2xs text-danger">{error}</p> : null}
    </Row>
  );
}

function DataTab() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const backups = useBackups();
  const [integrity, setIntegrity] = useState<boolean | null>(null);
  const create = useMutation({
    mutationFn: api.createBackup,
    onSuccess: async () => {
      toast(t("settings.saved"), "success");
      // A list fetch still in flight would be reused by invalidate (and return the old list).
      await qc.cancelQueries({ queryKey: qk.backups });
      await qc.invalidateQueries({ queryKey: qk.backups });
    },
    onError: () => toast(t("common.unknownError"), "danger"),
  });
  const restore = useMutation({ mutationFn: api.stageRestore, onSuccess: () => toast(t("settings.restoreStaged"), "success") });
  const check = useMutation({ mutationFn: api.integrity, onSuccess: (r) => setIntegrity(r.ok) });

  return (
    <div className="grid max-w-3xl gap-4">
      <Panel
        title={t("settings.backupTitle")}
        actions={
          <div className="flex gap-2">
            <ImportBackupButton />
            <Button size="sm" variant="primary" onClick={() => create.mutate()} disabled={create.isPending}>
              <DatabaseBackup /> {t("settings.backupNow")}
            </Button>
          </div>
        }
      >
        <p className="border-b border-border px-4 py-2.5 text-2xs leading-relaxed text-fg-muted">{t("settings.backupBody")}</p>
        {backups.data?.length === 0 ? (
          <EmptyState title={t("settings.noBackups")} />
        ) : (
          <ul className="divide-y divide-border">
            {backups.data?.map((b) => (
              <li key={b.name} className="flex h-9 items-center gap-3 px-4 text-xs">
                <span className="font-mono text-2xs" data-selectable>{b.name}</span>
                <span className="text-fg-faint tabular">{formatBytes(b.size_bytes)}</span>
                <span className="ml-auto text-fg-muted tabular">{formatDateTime(b.created_at, locale)}</span>
                <ExportBackupButton name={b.name} />
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={async () => {
                    if (await confirmDialog({ title: t("settings.restore"), body: t("settings.restoreConfirm", { name: b.name }), confirmLabel: t("settings.restore"), cancelLabel: t("common.cancel"), danger: true })) restore.mutate(b.name);
                  }}
                >
                  {t("settings.restore")}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel title={t("settings.integrity")} actions={<Button size="sm" onClick={() => check.mutate()} disabled={check.isPending}>{t("settings.runIntegrity")}</Button>}>
        <div className="px-4 py-3 text-xs">
          {integrity === null ? (
            <span className="text-fg-faint">—</span>
          ) : integrity ? (
            <span className="flex items-center gap-1.5 text-success"><CheckCircle2 className="size-3.5" /> {t("settings.integrityOk")}</span>
          ) : (
            <span className="flex items-center gap-1.5 text-danger"><TriangleAlert className="size-3.5" /> {t("settings.integrityFail")}</span>
          )}
        </div>
      </Panel>
    </div>
  );
}

function LogTab() {
  const { t, i18n } = useTranslation();
  const log = useQuery({ queryKey: qk.auditLog, queryFn: api.auditLog });
  return (
    <Panel title={t("settings.logTitle")} className="max-w-3xl">
      <p className="border-b border-border px-4 py-2.5 text-2xs text-fg-muted">{t("settings.logBody")}</p>
      <ul className="max-h-[60vh] divide-y divide-border overflow-y-auto">
        {log.data?.map((e) => (
          <li key={e.id} className="grid grid-cols-[150px_180px_1fr] items-center px-4 py-1.5 text-xs">
            <span className="text-fg-muted tabular">{formatDateTime(e.occurred_at, i18n.language === "en" ? "en-GB" : "tr-TR")}</span>
            <span className="font-mono text-2xs">{e.action}</span>
            <span className="truncate font-mono text-2xs text-fg-faint">{e.entity_type ? `${e.entity_type}:${e.entity_id ?? ""}` : ""}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function AboutTab() {
  const { t } = useTranslation();
  const sys = useSystemInfo();
  if (!sys.data) return <Skeleton className="h-40 w-full max-w-3xl" />;
  const d = sys.data;
  const rows: [string, string][] = [
    [t("settings.about.version"), d.version],
    [t("settings.about.env"), d.environment],
    [t("settings.about.schema"), `${d.schema_revision ?? "—"}${d.schema_revision === d.schema_head ? "" : ` → ${d.schema_head}`}`],
    [t("settings.about.store"), d.secure_store_backend ?? d.secure_store_error ?? "—"],
    [t("settings.about.runtime"), `Python ${d.python} · ${d.platform}`],
    [t("settings.about.dataDir"), d.data_dir],
  ];
  return (
    <Panel className="max-w-3xl">
      {rows.map(([k, v]) => (
        <Row key={k} label={k}>
          <span className="font-mono text-xs" data-selectable>{v}</span>
        </Row>
      ))}
    </Panel>
  );
}
