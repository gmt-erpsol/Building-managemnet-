#!/usr/bin/env bash
# Run the backend test-suite (about 5 minutes).
cd "$(dirname "$0")/../backend" && . .venv/bin/activate && python -m pytest -q --tb=line -p no:warnings "$@"
