#!/usr/bin/env bash
# Runs the API (http://127.0.0.1:1269) and the React app (http://localhost:5173) together.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

(cd "$ROOT/backend" && .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 1269) &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT INT TERM

cd "$ROOT/frontend" && npm run dev
