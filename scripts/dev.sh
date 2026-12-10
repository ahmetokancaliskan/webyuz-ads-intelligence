#!/usr/bin/env bash
# Browser-only development: backend on a fixed port + Vite dev server.
# Uses a throwaway data dir and a random per-run dev token. Never use in production.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${WEBYUZ_DEV_DATA_DIR:-$(mktemp -d)}"
PORT="${WEBYUZ_DEV_PORT:-8765}"
TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export WEBYUZ_DEV_TOKEN="$TOKEN" VITE_DEV_BACKEND_PORT="$PORT" VITE_DEV_BACKEND_TOKEN="$TOKEN"

(cd "$ROOT/backend" && uv run python -m webyuz_backend --env development --port "$PORT" \
  --data-dir "$DATA_DIR" --dev-token-env) &
BACK=$!
trap 'kill $BACK 2>/dev/null || true' EXIT
cd "$ROOT/apps/desktop" && pnpm dev
