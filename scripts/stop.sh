#!/usr/bin/env bash
pkill -f "manage.py runserver" 2>/dev/null
pkill -f "vite" 2>/dev/null
for p in "${BACKEND_PORT:-8010}" 5173; do fuser -k "$p"/tcp >/dev/null 2>&1; done
echo "stopped"
