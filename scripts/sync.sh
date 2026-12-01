#!/usr/bin/env bash
# Copy project from the Windows Documents folder into the Ubuntu home (keeps .venv, db, .env, migrations you generated).
set -e
SRC=/mnt/c/Users/Dell/Documents/triple-vox-erp/
DST="$HOME/triple-vox-erp/"
mkdir -p "$DST"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --exclude '.venv' --exclude 'db.sqlite3' --exclude '.env' --exclude '__pycache__' --exclude 'node_modules' "$SRC" "$DST"
else
  cp -ru "$SRC". "$DST"   # fallback: copy newer files only
fi
find "$DST" -name '*.sh' -exec sed -i 's/\r$//' {} + -exec chmod +x {} +
echo "Synced to $DST"
