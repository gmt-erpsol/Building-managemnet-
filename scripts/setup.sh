#!/usr/bin/env bash
# One-time setup for a new developer PC (Ubuntu / WSL / macOS). Safe to re-run.
#   bash scripts/setup.sh          install everything and prepare the database
#   bash scripts/setup.sh --test   ...and run the automated tests too
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
command -v python3 >/dev/null || { echo "Python 3.12+ is required (sudo apt install python3 python3-venv python3-pip)"; exit 1; }
command -v node >/dev/null || { echo "Node.js 20+ is required (https://nodejs.org or: sudo apt install nodejs npm)"; exit 1; }

echo "== Backend =="
cd "$ROOT/backend"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
[ -f "$ROOT/.env" ] || { cp "$ROOT/.env.example" "$ROOT/.env"; echo "created .env from .env.example"; }
# migrations are committed to git; this only creates new ones if you changed a model
python manage.py makemigrations --noinput
python manage.py migrate --noinput
python manage.py seed_demo_hr || true      # sample HR records for demo companies only
python manage.py seed_demo_fnb || true      # sample cafes, restaurant, menus, sales and requests for demo companies (never real ones)
python manage.py remove_demo_admin || true
python manage.py check

echo "== Frontend =="
cd "$ROOT/frontend"
[ -d node_modules ] || npm install --no-audit --no-fund

if [ "$1" = "--test" ]; then
  echo "== Tests =="
  cd "$ROOT/backend" && python -m pytest -q
fi
find "$ROOT/scripts" -name '*.sh' -exec sed -i 's/\r$//' {} + 2>/dev/null || true
echo
echo "SETUP COMPLETE. Start the app with:  bash scripts/dev.sh   then open http://localhost:5173"
echo "First login: Administrator / admin (the platform owner, created automatically). Create your companies there."
echo "Want sample data? Start with:  bash scripts/dev.sh --demo"
