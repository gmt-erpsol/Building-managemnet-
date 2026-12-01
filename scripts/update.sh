#!/usr/bin/env bash
# Apply a new batch from Windows Documents into ~/triple-vox-erp, then run backend tests.
# Usage: bash ~/triple-vox-erp/scripts/update.sh batch2.tar.gz
# The whole script is wrapped in a function so that bash has read it completely before the archive
# (which contains this very file) is unpacked over it.
main() {
  set -e
  ROOT="$(cd "$(dirname "$0")/.." && pwd)"
  tar xzf "/mnt/c/Users/Dell/Documents/triple-vox-erp/$1" -C "$ROOT"
  rm -f "$ROOT/frontend/src/pages/Properties.tsx"
  find "$ROOT/scripts" -name '*.sh' -exec sed -i 's/\r$//' {} + -exec chmod +x {} +
  cd "$ROOT/backend" && . .venv/bin/activate
  python -m pip install --quiet -r requirements.txt
  # every app has a migrations/__init__.py, so plain makemigrations covers all apps (including new ones)
  python manage.py makemigrations
  python manage.py migrate --noinput
  python -m pytest -q --tb=line -p no:warnings
  echo "UPDATE + TESTS COMPLETE"
}
main "$@"
exit $?
