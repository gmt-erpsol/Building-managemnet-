#!/usr/bin/env bash
# Apply a new batch from Windows Documents into ~/triple-vox-erp, then run backend tests.
# Usage: bash ~/triple-vox-erp/scripts/update.sh batch2.tar.gz [--fast]   (--fast skips the ~5 minute test run)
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
  python manage.py seed_demo_hr || true      # sample HR records for every demo company that has none yet (never touches real companies)
  python manage.py seed_demo_fnb || true      # sample cafes, restaurant, menus, sales and requests for demo companies (never real ones)
  python manage.py remove_demo_admin || true   # the old demo login admin / DemoPass-12345 is removed for good
  if [ "${2:-}" = "--fast" ]; then
    echo "UPDATE COMPLETE (tests skipped: --fast). Run the full tests now and then with: bash scripts/test.sh"
  else
    python -m pytest -q --tb=line -p no:warnings
    echo "UPDATE + TESTS COMPLETE"
  fi
}
main "$@"
exit $?
