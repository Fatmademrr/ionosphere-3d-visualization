#!/usr/bin/env bash
# Build the static demo client: export the catalogued datasets, then build frontend/dist.
# Needs the back end installed (`pip install -e backend`) and at least one dataset
# (`ionolander demo --all`). Serve frontend/dist with any static web server.
set -euo pipefail
cd "$(dirname "$0")/.."
python tools/static/export_static.py --out frontend/public/static-data --step "${STEP:-4}" --lod "${LOD:-1}"
cd frontend
npm run build:static
echo "Static build in frontend/dist (open it through a web server, e.g. npx vite preview --mode static)"
