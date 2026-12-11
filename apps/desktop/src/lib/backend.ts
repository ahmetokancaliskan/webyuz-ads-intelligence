/**
 * Backend discovery. In the desktop app the Rust shell owns the sidecar and
 * hands us {port, token} through a Tauri command. In browser-only development
 * (`pnpm dev` + scripts/dev-backend) the values come from Vite env vars.
 *
 * The token lives only in memory for the lifetime of the window.
 */
import { invoke } from "@tauri-apps/api/core";

export interface BackendInfo {
  baseUrl: string;
  token: string;
}

export type BackendStatus =
  | { state: "starting" }
  | { state: "ready"; port: number; token: string }
  | { state: "failed"; reason: string };

let cached: BackendInfo | null = null;

export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export async function resolveBackend(): Promise<BackendInfo> {
  if (cached) return cached;
  if (isTauri()) {
    const status = await invoke<BackendStatus>("backend_status");
    if (status.state === "ready") {
      cached = { baseUrl: `http://127.0.0.1:${status.port}`, token: status.token };
      return cached;
    }
    throw new BackendUnavailableError(status.state === "failed" ? status.reason : "starting", status.state);
  }
  const port = import.meta.env.VITE_DEV_BACKEND_PORT as string | undefined;
  const token = import.meta.env.VITE_DEV_BACKEND_TOKEN as string | undefined;
  if (!import.meta.env.DEV || !port || !token) {
    throw new BackendUnavailableError("not_configured", "failed");
  }
  cached = { baseUrl: `http://127.0.0.1:${port}`, token };
  return cached;
}

export class BackendUnavailableError extends Error {
  constructor(
    public readonly reason: string,
    public readonly state: "starting" | "failed",
  ) {
    super(`backend unavailable: ${reason}`);
  }
}

type LostListener = () => void;
const lostListeners = new Set<LostListener>();

/** Forget the cached port/token (after a backend restart they change). */
export function resetBackend(): void {
  cached = null;
}

/** Called by the API client when the backend stops answering or rejects the token. */
export function reportBackendLost(): void {
  if (!cached) return; // already reconnecting
  cached = null;
  for (const l of lostListeners) l();
}

export function onBackendLost(listener: LostListener): () => void {
  lostListeners.add(listener);
  return () => lostListeners.delete(listener);
}

/** Asks the shell for one more start after a terminal failure (desktop app only). */
export async function restartBackend(): Promise<void> {
  cached = null;
  if (isTauri()) await invoke<BackendStatus>("restart_backend");
}

/** test hook */
export function __setBackendForTests(info: BackendInfo | null): void {
  cached = info;
}
