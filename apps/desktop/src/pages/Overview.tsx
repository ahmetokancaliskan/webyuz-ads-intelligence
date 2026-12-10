import { ArrowRight, PlugZap } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import {
  Badge,
  PageHeader,
  Panel,
  Skeleton,
  StatusDot,
} from "@/components/ui/misc";
import {
  useAdsAccounts,
  useBackups,
  useClients,
  useCredentials,
  useGoogleConnections,
  useSystemInfo,
} from "@/hooks/queries";
import { formatDateTime } from "@/lib/utils";

/** Metrics that will be computed from Google Ads data (Phase 2+). Shown as pending, never as zero. */
const PENDING_METRICS = [
  "cost",
  "impressions",
  "clicks",
  "avgCpc",
  "ctr",
  "conversions",
  "costPerConv",
  "roas",
] as const;

export function OverviewPage() {
  const { t, i18n } = useTranslation();
  const clients = useClients({});
  const creds = useCredentials();
  const backups = useBackups();
  const sys = useSystemInfo();
  const conns = useGoogleConnections();
  const accounts = useAdsAccounts();
  const connCount = conns.data?.length ?? 0;
  const accountCount = accounts.data?.length ?? 0;
  const setupDone = connCount > 0 && accountCount > 0;
  const configured = creds.data?.items.filter((i) => i.configured).length ?? 0;
  const total = creds.data?.items.length ?? 3;
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";

  return (
    <>
      <PageHeader
        title={t("overview.title")}
        subtitle={t("overview.subtitle")}
      />
      <div className="grid gap-4 px-6 pb-8">
        {setupDone ? null : (
          <Panel>
            <div className="flex items-start gap-4 p-5">
              <div className="grid size-9 shrink-0 place-items-center rounded-md bg-accent-soft text-accent">
                <PlugZap className="size-4" />
              </div>
              <div className="min-w-0 flex-1">
                <h2 className="text-sm font-semibold">
                  {t("overview.noGoogleTitle")}
                </h2>
                <p className="mt-1 max-w-2xl text-xs leading-relaxed text-fg-muted">
                  {t("overview.noGoogleBody")}
                </p>
                <ol className="mt-3 space-y-1.5 text-xs">
                  <li className="flex items-center gap-2">
                    <StatusDot
                      tone={configured === total ? "success" : "warning"}
                    />
                    <span className="text-fg">{t("overview.step1")}</span>
                    <Badge
                      tone={configured === total ? "success" : "warning"}
                      className="tabular"
                    >
                      {configured}/{total}
                    </Badge>
                  </li>
                  <li
                    className={
                      connCount
                        ? "flex items-center gap-2"
                        : "flex items-center gap-2 text-fg-muted"
                    }
                  >
                    <StatusDot tone={connCount ? "success" : "neutral"} />{" "}
                    <Link to="/google-accounts" className="hover:underline">
                      {t("overview.step2")}
                    </Link>
                  </li>
                  <li className="flex items-center gap-2 text-fg-muted">
                    <StatusDot tone="neutral" /> {t("overview.step3")}
                  </li>
                </ol>
              </div>
              <Button asChild size="sm" variant="primary">
                <Link to="/settings?tab=google">
                  {t("overview.openSettings")} <ArrowRight />
                </Link>
              </Button>
            </div>
          </Panel>
        )}

        <Panel
          title={t("overview.metricsTitle")}
          actions={
            <Badge>
              {connCount
                ? t("overview.metricsSyncPending")
                : t("overview.metricsPending")}
            </Badge>
          }
        >
          <div className="grid grid-cols-4 divide-x divide-y divide-border xl:grid-cols-8 xl:divide-y-0">
            {PENDING_METRICS.map((m) => (
              <div key={m} className="px-4 py-3">
                <div className="truncate text-2xs text-fg-faint">
                  {t(`overview.metrics.${m}`)}
                </div>
                <div
                  className="mt-1 font-display text-lg text-fg-faint tabular"
                  aria-label="veri yok"
                >
                  —
                </div>
              </div>
            ))}
          </div>
        </Panel>

        <Panel title={t("overview.localTitle")}>
          <dl className="grid grid-cols-2 divide-x divide-border lg:grid-cols-5">
            <Stat
              label={t("overview.clients")}
              value={
                clients.isLoading ? null : String(clients.data?.total ?? 0)
              }
            />
            <Stat
              label={t("overview.googleConnections")}
              value={conns.isLoading ? null : String(connCount)}
            />
            <Stat
              label={t("overview.adsAccounts")}
              value={accounts.isLoading ? null : String(accountCount)}
            />
            <Stat
              label={t("overview.secureStore")}
              value={
                sys.isLoading
                  ? null
                  : sys.data?.secure_store_available
                    ? t("overview.available")
                    : t("overview.unavailable")
              }
              tone={sys.data?.secure_store_available ? "success" : "danger"}
            />
            <Stat
              label={t("overview.lastBackup")}
              value={
                backups.isLoading
                  ? null
                  : backups.data?.[0]
                    ? formatDateTime(backups.data[0].created_at, locale)
                    : t("overview.never")
              }
            />
          </dl>
        </Panel>
      </div>
    </>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: string | null;
  tone?: "success" | "danger";
}) {
  return (
    <div className="px-4 py-3">
      <dt className="text-2xs text-fg-faint">{label}</dt>
      <dd className="mt-1 flex items-center gap-1.5 text-sm font-medium tabular">
        {value === null ? (
          <Skeleton className="h-4 w-12" />
        ) : (
          <>
            {tone ? <StatusDot tone={tone} /> : null}
            {value}
          </>
        )}
      </dd>
    </div>
  );
}
