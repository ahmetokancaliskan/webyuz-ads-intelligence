import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui/misc";
import { toast } from "@/components/ui/toast";
import { qk, useNotifications } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import type { Notifications } from "@/lib/schemas";
import { formatDateTime } from "@/lib/utils";
import { useUi } from "@/stores/ui";

type Item = Notifications["items"][number];

const tone = { danger: "danger", warning: "warning", info: "neutral" } as const;

/** Where the user fixes the cause of an alert. */
function target(n: Item): { to: string; label: string } | null {
  if (n.kind === "needs_reauth" || n.kind === "connection_error") return { to: "/google-accounts", label: "notifications.goGoogle" };
  if (n.kind === "sync_failed") return { to: "/campaigns", label: "notifications.goAccount" };
  if (n.kind === "budget_high") return { to: "/settings?tab=google", label: "notifications.goSettings" };
  if (n.kind.startsWith("db_")) return { to: "/settings?tab=data", label: "notifications.goSettings" };
  if (n.kind === "autopilot_applied") return { to: "/history", label: "notifications.goHistory" };
  if (n.kind === "autopilot_stopped") return { to: "/settings?tab=general", label: "notifications.goSettings" };
  return null;
}

export function NotificationsPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const qc = useQueryClient();
  const q = useNotifications();
  const setAccount = useUi((s) => s.setReportAccountId);
  const read = useMutation({
    mutationFn: (keys?: string[]) => api.markNotificationsRead(keys),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.notifications }),
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.unknownError"), "danger"),
  });
  const data = q.data;

  return (
    <>
      <PageHeader
        title={t("notifications.title")}
        subtitle={data ? t("notifications.subtitle", { n: data.unread }) : " "}
        actions={
          <Button disabled={!data?.unread || read.isPending} onClick={() => read.mutate(undefined)}>
            <CheckCheck /> {t("notifications.readAll")}
          </Button>
        }
      />
      <div className="grid gap-4 px-6 pb-8">
        <p className="text-2xs text-fg-faint">{t("notifications.note")}</p>
        <Panel>
          {q.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-8 w-full" />
            </div>
          ) : q.isError ? (
            <ErrorState title={t("common.unknownError")} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
          ) : !data?.items.length ? (
            <EmptyState title={t("notifications.empty")} body={t("notifications.emptyBody")} />
          ) : (
            <ul className="divide-y divide-border">
              {data.items.map((n) => {
                const go = target(n);
                return (
                  <li key={n.key} className={`flex items-start gap-3 px-4 py-3 ${n.read ? "opacity-70" : ""}`}>
                    <Badge tone={tone[n.severity]} className="mt-0.5 shrink-0">
                      {t(`notifications.severity.${n.severity}`)}
                    </Badge>
                    <div className="min-w-0 flex-1">
                      <div className={`text-xs ${n.read ? "" : "font-semibold"}`}>{t(`notifications.kind.${n.kind}.title`, { ...n.params, defaultValue: n.kind })}</div>
                      <div className="mt-0.5 text-xs text-fg-muted">{t(`notifications.kind.${n.kind}.body`, { ...n.params, defaultValue: "" })}</div>
                      {n.since ? <div className="mt-0.5 text-2xs text-fg-faint">{formatDateTime(n.since, locale)}</div> : null}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {go ? (
                        <Button asChild size="sm">
                          <Link to={go.to} onClick={() => n.kind === "sync_failed" && n.entity_id && setAccount(n.entity_id)}>
                            {t(go.label as "notifications.goGoogle")}
                          </Link>
                        </Button>
                      ) : null}
                      {n.read ? null : (
                        <Button size="sm" variant="ghost" disabled={read.isPending} onClick={() => read.mutate([n.key])}>
                          {t("notifications.markRead")}
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
