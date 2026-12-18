#!/usr/bin/env bash
# Run LocalShare from source on Linux/macOS: ./run.sh [--share PATH ...] [--start-sharing] [--port N]
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install -q -r backend/requirements.txt
if [ ! -f frontend/dist/index.html ]; then (cd frontend && npm install --no-audit --no-fund && npm run build); fi
cd backend && exec python -m app "$@"
