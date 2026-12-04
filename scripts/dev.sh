#!/usr/bin/env bash
# Start backend + frontend in the background. Stop with scripts/stop.sh
#   bash scripts/dev.sh           fast start: only the platform owner login (Administrator / admin) is created on a new database
#   bash scripts/dev.sh --demo    ...and also generate the DEMO company (takes a few minutes on a NEW database, instant afterwards)
# Backend port defaults to 8010 (override: BACKEND_PORT=8000 bash scripts/dev.sh)
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export BACKEND_PORT="${BACKEND_PORT:-8010}"
mkdir -p "$ROOT/logs"
bash "$ROOT/scripts/stop.sh" >/dev/null 2>&1
sleep 1

cd "$ROOT/backend" && . .venv/bin/activate || { echo "Run scripts/setup.sh first"; exit 1; }
python manage.py makemigrations --check --dry-run >/dev/null 2>&1 || python manage.py makemigrations
python manage.py migrate --noinput >/dev/null
python manage.py seed_demo_hr >/dev/null 2>&1 || true   # sample HR records for demo companies only
python manage.py ensure_platform_owner
if [ "$1" = "--demo" ] || [ "${DEMO:-0}" = "1" ]; then echo "Preparing DEMO company (first time on a new database takes a few minutes)..."; python manage.py seed_demo; fi
nohup python manage.py runserver 0.0.0.0:$BACKEND_PORT > "$ROOT/logs/backend.log" 2>&1 &

cd "$ROOT/frontend"
if [ ! -d node_modules ]; then echo "Installing frontend packages (first run, a few minutes)..."; npm install --no-audit --no-fund || exit 1; fi
nohup npm run dev > "$ROOT/logs/frontend.log" 2>&1 &

for i in $(seq 1 60); do
  curl -fs http://localhost:$BACKEND_PORT/health/ >/dev/null 2>&1 && curl -fs http://localhost:5173/ >/dev/null 2>&1 && break
  sleep 1
done
echo
curl -fs http://localhost:$BACKEND_PORT/health/ >/dev/null && echo "backend : OK  http://localhost:$BACKEND_PORT/api/docs/" || { echo "backend FAILED - see logs/backend.log"; tail -20 "$ROOT/logs/backend.log"; }
curl -fs http://localhost:5173/ >/dev/null && echo "frontend: OK  http://localhost:5173/" || { echo "frontend FAILED - see logs/frontend.log"; tail -20 "$ROOT/logs/frontend.log"; }
echo
echo "Open http://localhost:5173 in your Windows browser."
echo "Platform owner (creates companies, administrators, appearance):  Administrator / admin   <- change this password after the first sign-in"
if [ "$1" = "--demo" ] || [ "${DEMO:-0}" = "1" ]; then echo "Demo company administrator:  admin / DemoPass-12345   (DEMO data - do not use in production)"; fi
