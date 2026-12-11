import { z } from "zod";

import { reportBackendLost, resolveBackend } from "./backend";
import {
  accountsOverviewSchema,
  aiAnalysisListSchema,
  aiAnalysisSchema,
  aiPreviewSchema,
  aiStatusSchema,
  chatOutSchema,
  changeListSchema,
  siteAuditSchema,
  reportExportSchema,
  changeSchema,
  adReportSchema,
  adsAccountSchema,
  apiErrorSchema,
  campaignReportSchema,
  clickQualitySchema,
  diagnosticSchema,
  metaAccountSchema,
  metaIdentitySchema,
  metaReportSchema,
  metaStatusSchema,
  authFlowSchema,
  authStartSchema,
  appSettingsSchema,
  autopilotRunSchema,
  autopilotStatusSchema,
  auditEntrySchema,
  auditInboxSchema,
  auditRunSchema,
  budgetOverviewSchema,
  backupSchema,
  clientListSchema,
  clientSchema,
  conversionActionsSchema,
  credentialsOverviewSchema,
  discoverySchema,
  googleConnectionSchema,
  integritySchema,
  notificationsSchema,
  keywordReportSchema,
  searchTermReportSchema,
  sectorSchema,
  syncEnqueueSchema,
  syncJobSchema,
  syncUsageSchema,
  systemInfoSchema,
  tagSchema,
  type AppSettings,
  type ChatTurn,
  type CredentialKind,
  type FindingStatus,
  type ReportFormat,
} from "./schemas";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details: { loc: (string | number)[]; msg: string }[] = [],
  ) {
    super(message);
  }
}

/** fetch to the local backend; a network failure or a rejected token means it restarted. */
async function send(path: string, init: RequestInit): Promise<Response> {
  const { baseUrl, token } = await resolveBackend();
  let res: Response;
  try {
    res = await fetch(`${baseUrl}/api/v1${path}`, {
      ...init,
      headers: { ...(init.headers as Record<string, string> | undefined), Authorization: `Bearer ${token}` },
      cache: "no-store",
      credentials: "omit",
    });
  } catch {
    reportBackendLost();
    throw new ApiError(0, "backend_unreachable", "backend unreachable");
  }
  if (res.status === 401) reportBackendLost();
  return res;
}

async function request<T>(method: string, path: string, schema: z.ZodType<T> | null, body?: unknown): Promise<T> {
  const res = await send(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw await errorOf(res);
  if (schema === null || res.status === 204 || res.status === 202) return undefined as T;
  return schema.parse(await res.json());
}

async function errorOf(res: Response): Promise<ApiError> {
  let parsed: z.infer<typeof apiErrorSchema> | null = null;
  try {
    parsed = apiErrorSchema.parse(await res.json());
  } catch {
    /* non-JSON error */
  }
  return new ApiError(res.status, parsed?.error.code ?? "http_error", parsed?.error.message ?? `HTTP ${res.status}`, parsed?.error.details ?? []);
}

/** Authenticated binary download (the backend token never goes into a URL). */
async function download(path: string, init: RequestInit = { method: "GET" }): Promise<Blob> {
  const res = await send(path, init);
  if (!res.ok) throw await errorOf(res);
  return res.blob();
}

/** base64url(UTF-8): HTTP headers carry Latin-1 only, passphrases may contain "ğ", "ş"… */
export function headerSafe(text: string): string {
  let bin = "";
  for (const b of new TextEncoder().encode(text)) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export type ClientQuery = { q?: string; sector?: string; tag?: string; include_archived?: boolean };

function qs(params: Record<string, string | number | boolean | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

export const api = {
  systemInfo: () => request("GET", "/system/info", systemInfoSchema),
  getSettings: () => request("GET", "/settings", appSettingsSchema),
  patchSettings: (patch: Partial<AppSettings>) => request("PATCH", "/settings", appSettingsSchema, patch),
  autopilotStatus: () => request("GET", "/autopilot", autopilotStatusSchema),
  runAutopilot: () => request("POST", "/autopilot/run", autopilotRunSchema),
  credentials: () => request("GET", "/credentials", credentialsOverviewSchema),
  setCredential: (kind: CredentialKind, value: string) => request("PUT", `/credentials/${kind}`, null, { value }),
  deleteCredential: (kind: CredentialKind) => request("DELETE", `/credentials/${kind}`, null),
  listClients: (q: ClientQuery) => request("GET", `/clients${qs({ ...q, limit: 500 })}`, clientListSchema),
  getClient: (id: string) => request("GET", `/clients/${encodeURIComponent(id)}`, clientSchema),
  createClient: (body: unknown) => request("POST", "/clients", clientSchema, body),
  updateClient: (id: string, body: unknown) => request("PATCH", `/clients/${encodeURIComponent(id)}`, clientSchema, body),
  deleteClient: (id: string) => request("DELETE", `/clients/${encodeURIComponent(id)}`, null),
  sectors: () => request("GET", "/sectors", sectorSchema.array()),
  tags: () => request("GET", "/tags", tagSchema.array()),
  backups: () => request("GET", "/maintenance/backups", backupSchema.array()),
  createBackup: () => request("POST", "/maintenance/backups", backupSchema),
  exportBackup: (name: string, passphrase: string) =>
    download(`/maintenance/backups/${encodeURIComponent(name)}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ passphrase }),
    }),
  importBackup: async (file: Blob, passphrase: string) => {
    const res = await send("/maintenance/backups/import", {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream", "X-Backup-Passphrase": headerSafe(passphrase) },
      body: file,
    });
    if (!res.ok) throw await errorOf(res);
    return backupSchema.parse(await res.json());
  },
  stageRestore: (name: string) => request("POST", `/maintenance/backups/${encodeURIComponent(name)}/restore`, null),
  integrity: () => request("GET", "/maintenance/integrity", integritySchema),
  auditLog: () => request("GET", "/maintenance/audit-log?limit=200", auditEntrySchema.array()),
  googleConnections: () => request("GET", "/google/connections", googleConnectionSchema.array()),
  startGoogleAuth: () => request("POST", "/google/connections/authorize", authStartSchema),
  startMeasurementAuth: (connectionId: string) =>
    request("POST", `/google/connections/${encodeURIComponent(connectionId)}/authorize-measurement`, authStartSchema),
  googleAuthFlow: (flowId: string) =>
    request("GET", `/google/connections/authorize/${encodeURIComponent(flowId)}`, authFlowSchema),
  cancelGoogleAuth: (flowId: string) =>
    request("DELETE", `/google/connections/authorize/${encodeURIComponent(flowId)}`, null),
  checkConnection: (id: string) =>
    request("POST", `/google/connections/${encodeURIComponent(id)}/check`, googleConnectionSchema),
  discoverAccounts: (id: string) =>
    request("POST", `/google/connections/${encodeURIComponent(id)}/discover`, discoverySchema),
  removeConnection: (id: string) =>
    request("DELETE", `/google/connections/${encodeURIComponent(id)}`, z.object({ revoked: z.boolean() })),
  adsAccounts: () => request("GET", "/google/ads-accounts", adsAccountSchema.array()),
  enqueueSync: (accountIds?: string[]) =>
    request("POST", "/sync", syncEnqueueSchema, { account_ids: accountIds ?? null }),
  syncJobs: () => request("GET", "/sync/jobs?limit=100", syncJobSchema.array()),
  syncUsage: () => request("GET", "/sync/usage", syncUsageSchema),
  campaignReport: (accountId: string, from: string, to: string) =>
    request("GET", `/reports/campaigns${qs({ account_id: accountId, date_from: from, date_to: to })}`, campaignReportSchema),
  clickQuality: (accountId: string, from: string, to: string) =>
    request("GET", `/reports/click-quality${qs({ account_id: accountId, date_from: from, date_to: to })}`, clickQualitySchema),
  diagnoseGoogle: (accountId: string) => request("POST", "/diagnostics/google", diagnosticSchema, { account_id: accountId }),
  diagnoseMeta: (accountId: string | null) => request("POST", "/diagnostics/meta", diagnosticSchema, { account_id: accountId }),
  metaStatus: () => request("GET", "/meta/status", metaStatusSchema),
  metaVerify: () => request("POST", "/meta/verify", metaIdentitySchema),
  metaAccounts: () => request("GET", "/meta/accounts", metaAccountSchema.array()),
  metaDiscover: () => request("POST", "/meta/accounts/discover", metaAccountSchema.array()),
  metaAssignClient: (id: string, clientId: string | null) =>
    request("PATCH", `/meta/accounts/${encodeURIComponent(id)}`, metaAccountSchema, { client_id: clientId }),
  metaSync: (id: string, days: 7 | 30 | 90) =>
    request("POST", `/meta/accounts/${encodeURIComponent(id)}/sync`, metaAccountSchema, { days }),
  metaReport: (id: string, from: string, to: string) =>
    request("GET", `/meta/accounts/${encodeURIComponent(id)}/report${qs({ date_from: from, date_to: to })}`, metaReportSchema),
  keywordReport: (accountId: string, from: string, to: string) =>
    request("GET", `/reports/keywords${qs({ account_id: accountId, date_from: from, date_to: to })}`, keywordReportSchema),
  notifications: () => request("GET", "/notifications", notificationsSchema),
  markNotificationsRead: (keys?: string[]) =>
    request("POST", "/notifications/read", z.object({ marked: z.number().int() }), { keys: keys ?? null }),
  accountsOverview: (from: string, to: string) =>
    request("GET", `/reports/accounts${qs({ date_from: from, date_to: to })}`, accountsOverviewSchema),
  adReport: (accountId: string, from: string, to: string) =>
    request("GET", `/reports/ads${qs({ account_id: accountId, date_from: from, date_to: to })}`, adReportSchema),
  conversionActions: (accountId: string) =>
    request("GET", `/reports/conversion-actions${qs({ account_id: accountId })}`, conversionActionsSchema),
  auditInbox: (status: string) => request("GET", `/audit/findings${qs({ status })}`, auditInboxSchema),
  budgetOverview: () => request("GET", "/reports/budget", budgetOverviewSchema),
  aiStatus: () => request("GET", "/ai/status", aiStatusSchema),
  aiPreview: (accountId: string) => request("GET", `/ai/preview/${encodeURIComponent(accountId)}`, aiPreviewSchema),
  aiAnalyze: (accountId: string) => request("POST", "/ai/analyses", aiAnalysisSchema, { account_id: accountId }),
  aiChat: (accountId: string, messages: ChatTurn[]) => request("POST", "/ai/chat", chatOutSchema, { account_id: accountId, messages }),
  aiHistory: (accountId: string) => request("GET", `/ai/analyses${qs({ account_id: accountId })}`, aiAnalysisListSchema),
  startSiteAudit: (clientId: string, pagespeed: boolean, measurement: boolean) =>
    request("POST", "/site-audits", siteAuditSchema, { client_id: clientId, pagespeed, measurement }),
  createReportExport: (body: { client_id: string; date_from: string; date_to: string; language: "tr" | "en"; format: ReportFormat }) =>
    request("POST", "/report-exports", reportExportSchema, body),
  reportExports: (clientId: string) => request("GET", `/report-exports${qs({ client_id: clientId })}`, reportExportSchema.array()),
  deleteReportExport: (id: string) => request("DELETE", `/report-exports/${encodeURIComponent(id)}`, null),
  reportExportFile: (id: string) => download(`/report-exports/${encodeURIComponent(id)}/file`),
  siteAudit: (id: string) => request("GET", `/site-audits/${encodeURIComponent(id)}`, siteAuditSchema),
  latestSiteAudit: (clientId: string) => request("GET", `/site-audits/latest${qs({ client_id: clientId })}`, siteAuditSchema.nullable()),
  changes: (accountId: string) => request("GET", `/changes${qs({ account_id: accountId })}`, changeListSchema),
  proposeFromFinding: (accountId: string, fingerprint: string) =>
    request("POST", "/changes/from-finding", changeSchema.array(), { account_id: accountId, fingerprint }),
  proposeNegative: (accountId: string, campaignId: string, text: string, matchType: "EXACT" | "PHRASE") =>
    request("POST", "/changes/negative", changeSchema, { account_id: accountId, campaign_id: campaignId, text, match_type: matchType }),
  changeAction: (id: string, step: "validate" | "apply" | "reject" | "revert") =>
    request("POST", `/changes/${encodeURIComponent(id)}/${step}`, changeSchema),
  latestAudit: (accountId: string) => request("GET", `/audit/latest${qs({ account_id: accountId })}`, auditRunSchema.nullable()),
  runAudit: (accountId: string) => request("POST", "/audit/run", auditRunSchema, { account_id: accountId }),
  setFindingState: (accountId: string, fingerprint: string, status: FindingStatus | null, snoozeDays?: number) =>
    request("PUT", "/audit/findings/state", null, { account_id: accountId, fingerprint, status, snooze_days: snoozeDays ?? null }),
  searchTermReport: (accountId: string, from: string, to: string, q: string, limit: number) =>
    request(
      "GET",
      `/reports/search-terms${qs({ account_id: accountId, date_from: from, date_to: to, q: q || undefined, limit })}`,
      searchTermReportSchema,
    ),
};
