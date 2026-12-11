import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  CheckCircle2,
  CircleDashed,
  Copy,
  Link2,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import {
  Badge,
  EmptyState,
  ErrorState,
  PageHeader,
  Panel,
  Skeleton,
} from "@/components/ui/misc";
import { Dialog, DialogContent } from "@/components/ui/overlay";
import { toast } from "@/components/ui/toast";
import {
  qk,
  useAdsAccounts,
  useCredentials,
  useGoogleConnections,
} from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { AuthStart, GoogleConnection } from "@/lib/schemas";
import { formatCustomerId, formatDateTime } from "@/lib/utils";

/** Turkish/English text for an error code coming from the backend or an auth flow. */
function useErrorText() {
  const { t, i18n } = useTranslation();
  return (code: string | null | undefined): string => {
    if (!code) return t("common.unknownError");
    const key = `google.errors.${code.replace(/[:.]/g, "_")}`;
    if (i18n.exists(key)) return t(key);
    if (code.startsWith("ads:"))
      return t("google.errors.ads", { code: code.slice(4) });
    return t("google.errors.generic", { code });
  };
}

export const ANALYTICS_SCOPE = "https://www.googleapis.com/auth/analytics.readonly";
export const TAGMANAGER_SCOPE = "https://www.googleapis.com/auth/tagmanager.readonly";

/** Which optional read-only measurement scopes a connection has (ADR-024). */
export function measurementAccess(c: Pick<GoogleConnection, "granted_scopes">) {
  return { ga4: c.granted_scopes.includes(ANALYTICS_SCOPE), gtm: c.granted_scopes.includes(TAGMANAGER_SCOPE) };
}

const statusTone = {
  active: "success",
  needs_reauth: "warning",
  error: "danger",
  revoked: "neutral",
} as const;

export function GoogleAccountsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const errorText = useErrorText();
  const creds = useCredentials();
  const conns = useGoogleConnections();
  const accounts = useAdsAccounts();
  const [flow, setFlow] = useState<AuthStart | null>(null);
  const [measurementFlow, setMeasurementFlow] = useState(false);

  const has = (k: string) =>
    creds.data?.items.find((i) => i.kind === k)?.configured ?? false;
  const storeOk = creds.data?.secure_store_available ?? false;
  const reqs: [string, boolean][] = [
    [t("google.req.secureStore"), storeOk],
    [t("google.req.developerToken"), has("google_ads_developer_token")],
    [t("google.req.clientId"), has("google_oauth_client_id")],
    [t("google.req.clientSecret"), has("google_oauth_client_secret")],
  ];
  const canConnect =
    storeOk &&
    has("google_oauth_client_id") &&
    has("google_oauth_client_secret");
  const canDiscover = has("google_ads_developer_token");

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: qk.googleConnections });
    void qc.invalidateQueries({ queryKey: qk.adsAccounts });
  };
  const onError = (e: unknown) =>
    toast(errorText(e instanceof ApiError ? e.code : null), "danger");

  const start = useMutation({
    mutationFn: api.startGoogleAuth,
    onSuccess: (f) => {
      setMeasurementFlow(false);
      setFlow(f);
    },
    onError,
  });
  const addMeasurement = useMutation({
    mutationFn: api.startMeasurementAuth,
    onSuccess: (f) => {
      setMeasurementFlow(true);
      setFlow(f);
    },
    onError,
  });
  const check = useMutation({
    mutationFn: api.checkConnection,
    onSuccess: (c) =>
      toast(
        c.status === "active"
          ? t("google.checkOk")
          : errorText(c.last_error_code),
        c.status === "active" ? "success" : "warning",
      ),
    onError,
    onSettled: refresh,
  });
  const discover = useMutation({
    mutationFn: api.discoverAccounts,
    onSuccess: (d) => {
      toast(
        t("google.discovered", {
          total: d.accounts_total,
          fresh: d.new_accounts,
          ops: d.operations_used,
        }),
        "success",
      );
      if (d.failed.length)
        toast(t("google.discoverPartial", { n: d.failed.length }), "warning");
    },
    onError,
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: api.removeConnection,
    onSuccess: (r) =>
      toast(
        r.revoked ? t("google.removed") : t("google.removedNoRevoke"),
        r.revoked ? "success" : "warning",
      ),
    onError,
    onSettled: refresh,
  });

  const onRemove = async (c: GoogleConnection) => {
    const ok = await confirmDialog({
      title: t("google.removeTitle"),
      body: t("google.removeBody", { email: c.email }),
      confirmLabel: t("common.remove"),
      cancelLabel: t("common.cancel"),
      danger: true,
    });
    if (ok) remove.mutate(c.id);
  };

  const onFlowDone = (connectionId: string | null) => {
    setFlow(null);
    refresh();
    if (measurementFlow) {
      toast(t("google.measurement.added"), "success");
      return;
    }
    toast(t("google.connected"), "success");
    if (connectionId && canDiscover) discover.mutate(connectionId);
  };

  return (
    <>
      <PageHeader
        title={t("google.title")}
        subtitle={t("google.subtitle")}
        actions={
          <Button
            variant="primary"
            disabled={!canConnect || start.isPending}
            onClick={() => start.mutate()}
            title={canConnect ? undefined : t("google.connectNeedsSetup")}
          >
            {start.isPending ? <Loader2 className="animate-spin" /> : <Link2 />}{" "}
            {t("google.connect")}
          </Button>
        }
      />
      <div className="grid gap-4 px-6 pb-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
        <Panel title={t("google.wizardTitle")}>
          <div className="p-4">
            <p className="text-xs leading-relaxed text-fg-muted">
              {t("google.wizardBody")}
            </p>
            <ul className="mt-3 divide-y divide-border rounded-md border border-border">
              {reqs.map(([label, ok]) => (
                <li
                  key={label}
                  className="flex h-9 items-center gap-2.5 px-3 text-xs"
                >
                  {creds.isLoading ? (
                    <Skeleton className="size-3.5 rounded-full" />
                  ) : ok ? (
                    <CheckCircle2 className="size-3.5 text-success" />
                  ) : (
                    <CircleDashed className="size-3.5 text-fg-faint" />
                  )}
                  <span className="flex-1">{label}</span>
                  {!creds.isLoading && (
                    <Badge tone={ok ? "success" : "warning"}>
                      {ok ? t("common.configured") : t("common.notConfigured")}
                    </Badge>
                  )}
                </li>
              ))}
            </ul>
            <div className="mt-3 flex items-center justify-between">
              <span className="text-2xs text-fg-faint">
                {t("google.docsHint")}
              </span>
              <Button asChild size="sm">
                <Link to="/settings?tab=google">{t("google.configure")}</Link>
              </Button>
            </div>
          </div>
        </Panel>

        <Panel
          title={t("google.connectionsTitle")}
          actions={
            conns.data?.length ? <Badge>{conns.data.length}</Badge> : null
          }
        >
          {conns.isLoading ? (
            <div className="space-y-2 p-4">
              <Skeleton className="h-8 w-full" />
              <Skeleton className="h-8 w-full" />
            </div>
          ) : conns.isError ? (
            <ErrorState
              title={t("common.unknownError")}
              onRetry={() => void conns.refetch()}
              retryLabel={t("common.retry")}
            />
          ) : !conns.data?.length ? (
            <EmptyState
              title={t("google.noConnections")}
              body={
                canConnect
                  ? t("google.noConnectionsBody")
                  : t("google.connectNeedsSetup")
              }
            />
          ) : (
            <ul
              className="divide-y divide-border"
              aria-label={t("google.connectionsTitle")}
            >
              {conns.data.map((c) => {
                const busy =
                  (check.isPending && check.variables === c.id) ||
                  (discover.isPending && discover.variables === c.id) ||
                  (remove.isPending && remove.variables === c.id);
                return (
                  <li
                    key={c.id}
                    className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2.5 text-xs"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate font-medium">{c.email}</span>
                        <Badge tone={statusTone[c.status]}>
                          {t(`google.status.${c.status}`)}
                        </Badge>
                      </div>
                      <div className="mt-0.5 text-2xs text-fg-faint">
                        {t("google.accountCount", { n: c.account_count })}
                        {" · "}
                        {c.last_discovered_at
                          ? t("google.lastDiscovered", {
                              at: formatDateTime(c.last_discovered_at),
                            })
                          : t("google.neverDiscovered")}
                        {c.last_error_code && c.status !== "active"
                          ? ` · ${errorText(c.last_error_code)}`
                          : null}
                      </div>
                      <MeasurementLine c={c} />
                    </div>
                    <div className="flex items-center gap-1">
                      {busy ? (
                        <Loader2 className="size-3.5 animate-spin text-fg-faint" />
                      ) : null}
                      {c.status === "needs_reauth" ? (
                        <Button
                          size="sm"
                          variant="primary"
                          disabled={!canConnect || start.isPending}
                          onClick={() => start.mutate()}
                        >
                          <ShieldCheck /> {t("google.reauth")}
                        </Button>
                      ) : null}
                      {c.status === "active" && !(measurementAccess(c).ga4 && measurementAccess(c).gtm) ? (
                        <Button
                          size="sm"
                          disabled={busy || !canConnect || addMeasurement.isPending}
                          onClick={() => addMeasurement.mutate(c.id)}
                          title={t("google.measurement.addHint")}
                        >
                          <BarChart3 /> {t("google.measurement.add")}
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        disabled={busy}
                        onClick={() => check.mutate(c.id)}
                        title={t("google.checkHint")}
                      >
                        <RefreshCw /> {t("google.check")}
                      </Button>
                      <Button
                        size="sm"
                        disabled={busy || !canDiscover}
                        onClick={() => discover.mutate(c.id)}
                        title={
                          canDiscover
                            ? t("google.discoverHint")
                            : t("google.discoverNeedsToken")
                        }
                      >
                        <Search /> {t("google.discover")}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void onRemove(c)}
                        aria-label={t("common.remove")}
                      >
                        <Trash2 />
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        <Panel
          className="lg:col-span-2"
          title={t("google.accountsTitle")}
          actions={
            accounts.data?.length ? <Badge>{accounts.data.length}</Badge> : null
          }
        >
          {accounts.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-8 w-full" />
            </div>
          ) : !accounts.data?.length ? (
            <EmptyState
              title={t("google.noAccounts")}
              body={t("google.noAccountsBody")}
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-left text-2xs text-fg-faint uppercase">
                  <tr className="border-b border-border">
                    <th className="px-4 py-2 font-medium">
                      {t("google.col.name")}
                    </th>
                    <th className="px-4 py-2 font-medium">
                      {t("google.col.customerId")}
                    </th>
                    <th className="px-4 py-2 font-medium">
                      {t("google.col.currency")}
                    </th>
                    <th className="px-4 py-2 font-medium">
                      {t("google.col.status")}
                    </th>
                    <th className="px-4 py-2 font-medium">
                      {t("google.col.access")}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {accounts.data.map((a) => (
                    <tr key={a.id}>
                      <td className="px-4 py-2">
                        <span className="font-medium">
                          {a.descriptive_name ?? "—"}
                        </span>
                        {a.is_manager ? (
                          <Badge className="ml-2">{t("google.manager")}</Badge>
                        ) : null}
                        {a.is_test_account ? (
                          <Badge className="ml-2" tone="warning">
                            {t("google.test")}
                          </Badge>
                        ) : null}
                      </td>
                      <td className="px-4 py-2 font-mono tabular-nums">
                        {formatCustomerId(a.customer_id)}
                      </td>
                      <td className="px-4 py-2">{a.currency_code ?? "—"}</td>
                      <td className="px-4 py-2">
                        {a.status
                          ? t(`google.adsStatus.${a.status}`, {
                              defaultValue: a.status,
                            })
                          : "—"}
                      </td>
                      <td className="px-4 py-2 text-fg-muted">
                        {a.access.length === 0
                          ? t("google.noAccess")
                          : a.access
                              .map((p) =>
                                p.login_customer_id
                                  ? t("google.viaManager", {
                                      id: formatCustomerId(p.login_customer_id),
                                      email: p.connection_email,
                                    })
                                  : t("google.direct", {
                                      email: p.connection_email,
                                    }),
                              )
                              .join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      {flow ? (
        <AuthFlowDialog
          start={flow}
          onClose={() => setFlow(null)}
          onCompleted={onFlowDone}
        />
      ) : null}
    </>
  );
}

function MeasurementLine({ c }: { c: GoogleConnection }) {
  const { t } = useTranslation();
  const m = measurementAccess(c);
  return (
    <div className="mt-0.5 text-2xs text-fg-faint" data-testid="measurement-access">
      {t("google.measurement.ga4")}: {m.ga4 ? t("google.measurement.granted") : t("google.measurement.missing")}
      {" · "}
      {t("google.measurement.gtm")}: {m.gtm ? t("google.measurement.granted") : t("google.measurement.missing")}
    </div>
  );
}

function AuthFlowDialog({
  start,
  onClose,
  onCompleted,
}: {
  start: AuthStart;
  onClose: () => void;
  onCompleted: (connectionId: string | null) => void;
}) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const status = useQuery({
    queryKey: ["google", "flow", start.flow_id],
    queryFn: () => api.googleAuthFlow(start.flow_id),
    refetchInterval: (q) =>
      q.state.data && q.state.data.status !== "pending" ? false : 1000,
  });
  const state = status.data?.status ?? "pending";

  const reported = useRef(false);
  useEffect(() => {
    if (status.data?.status === "completed" && !reported.current) {
      reported.current = true;
      onCompleted(status.data.connection_id);
    }
  }, [status.data, onCompleted]);

  const cancel = () => {
    if (state === "pending")
      void api.cancelGoogleAuth(start.flow_id).catch(() => undefined);
    onClose();
  };

  const copy = () => {
    void navigator.clipboard.writeText(start.authorization_url).then(
      () => toast(t("google.flow.copied"), "success"),
      () => toast(t("common.unknownError"), "danger"),
    );
  };

  return (
    <Dialog open onOpenChange={(open) => !open && cancel()}>
      <DialogContent
        title={t("google.flow.title")}
        footer={
          <Button onClick={cancel}>
            {state === "pending" ? t("common.cancel") : t("common.close")}
          </Button>
        }
      >
        {state === "pending" ? (
          <div className="space-y-3 text-xs">
            <p className="flex items-center gap-2">
              <Loader2 className="size-4 animate-spin text-accent" />{" "}
              {t("google.flow.waiting")}
            </p>
            <p className="text-fg-muted">
              {start.browser_opened
                ? t("google.flow.browserOpened")
                : t("google.flow.browserFailed")}
            </p>
            <p className="text-fg-muted">{t("google.flow.unverifiedHint")}</p>
            <Button size="sm" onClick={copy}>
              <Copy /> {t("google.flow.copyLink")}
            </Button>
          </div>
        ) : state === "failed" || state === "cancelled" ? (
          <p role="alert" className="text-xs text-danger">
            {errorText(status.data?.error_code)}
          </p>
        ) : (
          <p className="text-xs">{t("google.connected")}</p>
        )}
      </DialogContent>
    </Dialog>
  );
}
