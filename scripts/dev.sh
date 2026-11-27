#!/usr/bin/env bash
# Run API + web app together for local development.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=.venv/Scripts/python.exe
[ -x "$PY" ] || PY=.venv/bin/python

( cd backend && PYTHONPATH=src "../$PY" -m hiring.cli serve --port 8010 ) &
API=$!
trap 'kill $API 2>/dev/null || true' EXIT

cd frontend && npm run dev
