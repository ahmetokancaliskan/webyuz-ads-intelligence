import { CheckCircle2, CircleDashed, Link2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Badge, EmptyState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { Tooltip } from "@/components/ui/overlay";
import { useCredentials } from "@/hooks/queries";

export function GoogleAccountsPage() {
  const { t } = useTranslation();
  const creds = useCredentials();
  const has = (k: string) => creds.data?.items.find((i) => i.kind === k)?.configured ?? false;
  const reqs: [string, boolean][] = [
    [t("google.req.secureStore"), creds.data?.secure_store_available ?? false],
    [t("google.req.developerToken"), has("google_ads_developer_token")],
    [t("google.req.clientId"), has("google_oauth_client_id")],
    [t("google.req.clientSecret"), has("google_oauth_client_secret")],
  ];

  return (
    <>
      <PageHeader
        title={t("google.title")}
        subtitle={t("google.subtitle")}
        actions={
          <Tooltip content={t("google.connectPhase")} side="bottom">
            <span>
              <Button variant="primary" disabled>
                <Link2 /> {t("google.connect")}
              </Button>
            </span>
          </Tooltip>
        }
      />
      <div className="grid gap-4 px-6 pb-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <Panel title={t("google.wizardTitle")}>
          <div className="p-4">
            <p className="text-xs leading-relaxed text-fg-muted">{t("google.wizardBody")}</p>
            <ul className="mt-3 divide-y divide-border rounded-md border border-border">
              {reqs.map(([label, ok]) => (
                <li key={label} className="flex h-9 items-center gap-2.5 px-3 text-xs">
                  {creds.isLoading ? (
                    <Skeleton className="size-3.5 rounded-full" />
                  ) : ok ? (
                    <CheckCircle2 className="size-3.5 text-success" />
                  ) : (
                    <CircleDashed className="size-3.5 text-fg-faint" />
                  )}
                  <span className="flex-1">{label}</span>
                  {!creds.isLoading && <Badge tone={ok ? "success" : "warning"}>{ok ? t("common.configured") : t("common.notConfigured")}</Badge>}
                </li>
              ))}
            </ul>
            <div className="mt-3 flex items-center justify-between">
              <span className="text-2xs text-fg-faint">{t("google.docsHint")}</span>
              <Button asChild size="sm">
                <Link to="/settings?tab=google">{t("google.configure")}</Link>
              </Button>
            </div>
          </div>
        </Panel>
        <Panel title={t("google.connectionsTitle")} actions={<Badge>{t("common.phase", { n: 2 })}</Badge>}>
          <EmptyState title={t("google.noConnections")} body={t("google.connectPhase")} />
        </Panel>
      </div>
    </>
  );
}
