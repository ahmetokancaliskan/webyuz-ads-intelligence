import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RotateCcw, ServerCrash } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { BackendUnavailableError, isTauri, onBackendLost, resolveBackend, restartBackend } from "@/lib/backend";

const BACKEND_KEY = ["backend"] as const;

/**
 * Blocks the UI until the sidecar has completed its handshake. While the
 * Rust shell reports "starting" we poll; "failed" offers one manual retry.
 * When a request finds the backend gone (the shell restarts it with a new
 * port and token), the gate reconnects and then refreshes every query.
 */
export function BackendGate({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [reconnecting, setReconnecting] = useState(false);
  const lost = useRef(false);
  const q = useQuery({
    queryKey: BACKEND_KEY,
    queryFn: resolveBackend,
    retry: (count, err) => err instanceof BackendUnavailableError && err.state === "starting" && count < 120,
    retryDelay: 250,
    staleTime: Infinity,
  });

  useEffect(
    () =>
      onBackendLost(() => {
        lost.current = true;
        setReconnecting(true);
        void qc.resetQueries({ queryKey: BACKEND_KEY });
      }),
    [qc],
  );

  useEffect(() => {
    if (q.isSuccess && lost.current) {
      lost.current = false;
      setReconnecting(false);
      void qc.invalidateQueries({ predicate: (query) => query.queryKey[0] !== BACKEND_KEY[0] });
    }
  }, [q.isSuccess, q.data, qc]);

  if (q.isSuccess) return <>{children}</>;

  if (q.isError) {
    const reason = q.error instanceof BackendUnavailableError ? q.error.reason : String(q.error);
    const known = reason === "migration_failed" ? t("backend.migrationFailed") : null;
    return (
      <div className="grid h-full place-items-center">
        <div role="alert" className="max-w-md text-center">
          <ServerCrash className="mx-auto mb-3 size-6 text-danger" />
          <h1 className="text-sm font-semibold">{t("backend.failedTitle")}</h1>
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">
            {reason === "not_configured"
              ? t("backend.notConfigured")
              : (known ?? t("backend.failedBody", { path: "%APPDATA%\\com.webyuz.adsintelligence\\logs" }))}
          </p>
          {reason !== "not_configured" ? <p className="mt-2 font-mono text-2xs text-fg-faint" data-selectable>{reason}</p> : null}
          {isTauri() && reason !== "not_configured" ? (
            <Button
              className="mt-3"
              size="sm"
              onClick={() => {
                lost.current = true;
                void restartBackend().finally(() => qc.resetQueries({ queryKey: BACKEND_KEY }));
              }}
            >
              <RotateCcw /> {t("backend.retry")}
            </Button>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="grid h-full place-items-center text-xs text-fg-muted">
      <span className="flex items-center gap-2" role="status">
        <Loader2 className="size-3.5 animate-spin" /> {reconnecting ? t("backend.reconnecting") : t("backend.starting")}
      </span>
    </div>
  );
}
