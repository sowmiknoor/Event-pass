#!/usr/bin/env bash
# One-time setup: backend venv + deps, .env files, databases, migrations, demo data, frontend deps.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Postgres.app CLI tools, if installed (macOS)
PGAPP=/Applications/Postgres.app/Contents/Versions/latest/bin
[ -d "$PGAPP" ] && export PATH="$PGAPP:$PATH"

echo "==> Backend"
cd "$ROOT/backend"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements-dev.txt
if [ ! -f .env ]; then
  cp .env.example .env
  secret=$(.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))")
  sed -i.bak "s|^JWT_SECRET=change-me|JWT_SECRET=$secret|" .env && rm -f .env.bak
  echo "    created backend/.env"
fi

if command -v createdb >/dev/null; then
  for db in eventpass_dev eventpass_test; do
    createdb -h localhost -U postgres "$db" 2>/dev/null && echo "    created database $db" || true
  done
else
  echo "    createdb not found - make sure eventpass_dev and eventpass_test exist (or run: docker compose up -d)"
fi

.venv/bin/alembic upgrade head
.venv/bin/python seed.py

echo "==> Frontend"
cd "$ROOT/frontend"
[ -f .env ] || cp .env.example .env
npm install --silent

echo "==> Done. Start everything with: ./scripts/dev.sh"
