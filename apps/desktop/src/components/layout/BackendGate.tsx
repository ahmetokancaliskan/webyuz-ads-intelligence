import { useQuery } from "@tanstack/react-query";
import { Loader2, ServerCrash } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { BackendUnavailableError, resolveBackend } from "@/lib/backend";

/**
 * Blocks the UI until the sidecar has completed its handshake. While the
 * Rust shell reports "starting" we poll; a "failed" state is terminal.
 */
export function BackendGate({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["backend"],
    queryFn: resolveBackend,
    retry: (count, err) => err instanceof BackendUnavailableError && err.state === "starting" && count < 120,
    retryDelay: 250,
    staleTime: Infinity,
  });

  if (q.isSuccess) return <>{children}</>;

  if (q.isError) {
    const reason = q.error instanceof BackendUnavailableError ? q.error.reason : String(q.error);
    return (
      <div className="grid h-full place-items-center">
        <div role="alert" className="max-w-md text-center">
          <ServerCrash className="mx-auto mb-3 size-6 text-danger" />
          <h1 className="text-sm font-semibold">{t("backend.failedTitle")}</h1>
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">
            {reason === "not_configured" ? t("backend.notConfigured") : t("backend.failedBody", { path: "%APPDATA%\\WebYuzAdsIntelligence\\logs" })}
          </p>
          {reason !== "not_configured" ? <p className="mt-2 font-mono text-2xs text-fg-faint" data-selectable>{reason}</p> : null}
        </div>
      </div>
    );
  }

  return (
    <div className="grid h-full place-items-center text-xs text-fg-muted">
      <span className="flex items-center gap-2">
        <Loader2 className="size-3.5 animate-spin" /> {t("backend.starting")}
      </span>
    </div>
  );
}
