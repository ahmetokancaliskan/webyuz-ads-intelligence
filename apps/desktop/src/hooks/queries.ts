import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type ClientQuery } from "@/lib/api";
import type { AppSettings } from "@/lib/schemas";

export const qk = {
  system: ["system"] as const,
  settings: ["settings"] as const,
  autopilot: ["autopilot"] as const,
  credentials: ["credentials"] as const,
  clients: (q: ClientQuery) => ["clients", q] as const,
  sectors: ["sectors"] as const,
  backups: ["backups"] as const,
  auditLog: ["auditLog"] as const,
  googleConnections: ["google", "connections"] as const,
  adsAccounts: ["google", "adsAccounts"] as const,
  syncJobs: ["sync", "jobs"] as const,
  syncUsage: ["sync", "usage"] as const,
  campaignReport: (accountId: string, from: string, to: string) => ["reports", "campaigns", accountId, from, to] as const,
  notifications: ["notifications"] as const,
  auditLatest: (accountId: string) => ["audit", "latest", accountId] as const,
  auditInbox: (status: string) => ["audit", "inbox", status] as const,
  budget: ["reports", "budget"] as const,
  aiStatus: ["ai", "status"] as const,
  aiPreview: (accountId: string) => ["ai", "preview", accountId] as const,
  aiHistory: (accountId: string) => ["ai", "history", accountId] as const,
  changes: (accountId: string) => ["changes", accountId] as const,
  siteAuditLatest: (clientId: string) => ["site-audit", "latest", clientId] as const,
  reportExports: (clientId: string) => ["report-exports", clientId] as const,
  accountsOverview: (from: string, to: string) => ["reports", "accounts", from, to] as const,
  adReport: (accountId: string, from: string, to: string) => ["reports", "ads", accountId, from, to] as const,
  conversionActions: (accountId: string) => ["reports", "conversion-actions", accountId] as const,
  clickQuality: (accountId: string, from: string, to: string) => ["reports", "click-quality", accountId, from, to] as const,
  metaStatus: ["meta", "status"] as const,
  metaAccounts: ["meta", "accounts"] as const,
  metaReport: (accountId: string, from: string, to: string) => ["meta", "report", accountId, from, to] as const,
  keywordReport: (accountId: string, from: string, to: string) => ["reports", "keywords", accountId, from, to] as const,
  searchTermReport: (accountId: string, from: string, to: string, q: string, limit: number) =>
    ["reports", "search-terms", accountId, from, to, q, limit] as const,
};

export const useSystemInfo = () => useQuery({ queryKey: qk.system, queryFn: api.systemInfo, staleTime: 60_000 });
export const useSettings = () => useQuery({ queryKey: qk.settings, queryFn: api.getSettings, staleTime: Infinity });
export const useSectors = () => useQuery({ queryKey: qk.sectors, queryFn: api.sectors, staleTime: Infinity });
export const useCredentials = () => useQuery({ queryKey: qk.credentials, queryFn: api.credentials });
export const useBackups = () => useQuery({ queryKey: qk.backups, queryFn: api.backups });
export const useClients = (q: ClientQuery) =>
  useQuery({ queryKey: qk.clients(q), queryFn: () => api.listClients(q), placeholderData: (prev) => prev });

export function usePatchSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<AppSettings>) => api.patchSettings(patch),
    onMutate: async (patch) => {
      await qc.cancelQueries({ queryKey: qk.settings });
      const prev = qc.getQueryData<AppSettings>(qk.settings);
      if (prev) qc.setQueryData(qk.settings, { ...prev, ...patch });
      return { prev };
    },
    onError: (_e, _p, ctx) => ctx?.prev && qc.setQueryData(qk.settings, ctx.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.settings }),
  });
}

export const useGoogleConnections = () => useQuery({ queryKey: qk.googleConnections, queryFn: api.googleConnections });
export const useAdsAccounts = () => useQuery({ queryKey: qk.adsAccounts, queryFn: api.adsAccounts });

/** Alerts are derived on the backend from current state; a slow poll keeps the badge fresh. */
export const useNotifications = () =>
  useQuery({ queryKey: qk.notifications, queryFn: api.notifications, refetchInterval: 60_000, staleTime: 30_000 });
