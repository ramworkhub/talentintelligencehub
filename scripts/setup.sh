#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PY=python3
command -v "$PY" >/dev/null || PY=python

if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi

VENV_PY=.venv/Scripts/python.exe
[ -x "$VENV_PY" ] || VENV_PY=.venv/bin/python

"$VENV_PY" -m pip install -q --upgrade pip
"$VENV_PY" -m pip install -q -e "backend[dev]"

cd frontend && npm install --no-audit --no-fund
cd ../backend
PYTHONPATH=src ../.venv/Scripts/python.exe -m hiring.cli reset 2>/dev/null || \
  PYTHONPATH=src "$VENV_PY" -m hiring.cli reset

echo
echo "Ready. Start the API:  cd backend && PYTHONPATH=src ../.venv/Scripts/python.exe -m hiring.cli serve"
echo "Start the web app:     cd frontend && npm run dev"
