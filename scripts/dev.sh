#!/usr/bin/env bash
# Set up and run the whole IONOLANDER system locally in one go:
#   1. Python virtual environment in .venv with the back end (and the GPU extra that fits this machine)
#   2. client dependencies and production build (frontend/dist)
#   3. demo datasets, if the catalogue is empty (synthetic, no downloads)
#   4. `ionolander serve`: API and client on http://127.0.0.1:${PORT:-8000}
#
# Usage:  scripts/dev.sh            set up what is missing, then serve
#         scripts/dev.sh --setup    set up only
#         PORT=8001 scripts/dev.sh  another port
# Re-running is cheap: finished steps are skipped. Data goes to $IONOLANDER_DATA_DIR (default ./data).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PORT="${PORT:-8000}"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"

step() { printf '\n==> %s\n' "$*"; }

# 1. back end ------------------------------------------------------------------------------------
if [ ! -x "$VENV/bin/ionolander" ]; then
  step "creating $VENV and installing the back end"
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "Python 3.12 or newer is needed")'
  python3 -m venv "$VENV"
  "$PY" -m pip install --upgrade pip >/dev/null
  extras="dev"
  if [ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "arm64" ]; then
    extras="dev,metal"                    # Apple-silicon GPU
  elif command -v nvidia-smi >/dev/null 2>&1; then
    extras="dev,gpu"                      # NVIDIA GPU
  fi
  "$PY" -m pip install -e "backend[$extras]"
fi
"$VENV/bin/ionolander" device

# 2. client --------------------------------------------------------------------------------------
if ! command -v npm >/dev/null 2>&1; then
  echo "npm not found: install Node 20 or newer (https://nodejs.org)" >&2
  exit 1
fi
if [ ! -d frontend/node_modules ]; then
  step "installing client dependencies"
  (cd frontend && npm ci)
fi
if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html -newer frontend/dist/index.html -print -quit)" ]; then
  step "building the client"
  (cd frontend && npm run build)
fi

[ "${1:-}" = "--setup" ] && { step "set up; start with scripts/dev.sh"; exit 0; }

# 3. data ----------------------------------------------------------------------------------------
if [ -z "$("$VENV/bin/ionolander" datasets --json | "$PY" -c 'import json,sys; print(json.load(sys.stdin) or "")')" ]; then
  step "no datasets yet: building demo datasets (synthetic, no downloads)"
  "$VENV/bin/ionolander" demo --all
fi

# 4. serve ---------------------------------------------------------------------------------------
step "serving on http://127.0.0.1:$PORT (Ctrl+C to stop)"
exec "$VENV/bin/ionolander" serve --port "$PORT"
