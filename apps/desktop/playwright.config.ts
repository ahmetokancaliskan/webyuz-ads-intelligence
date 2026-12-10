import { defineConfig } from "@playwright/test";

// Random port: avoids TIME_WAIT collisions between consecutive runs.
const PORT = Number(process.env.E2E_BACKEND_PORT ?? 20000 + Math.floor(Math.random() * 20000));
const TOKEN = "e2e-dev-token-0123456789-abcdefghijklmnopqrstuvwxyz";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  fullyParallel: false,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:1420",
    viewport: { width: 1440, height: 900 },
    // Uses the system Chrome when Playwright's bundled browser is unavailable.
    ...(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}),
    locale: "tr-TR",
  },
  webServer: [
    {
      command: `rm -rf /tmp/webyuz-e2e && cd ../../backend && WEBYUZ_DEV_TOKEN=${TOKEN} uv run python -m webyuz_backend --env development --port ${PORT} --data-dir /tmp/webyuz-e2e --dev-token-env`,
      url: undefined,
      port: PORT,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "pnpm dev",
      port: 1420,
      reuseExistingServer: false,
      env: { VITE_DEV_BACKEND_PORT: String(PORT), VITE_DEV_BACKEND_TOKEN: TOKEN },
      timeout: 60_000,
    },
  ],
});
