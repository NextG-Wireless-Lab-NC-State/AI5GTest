#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export NEXTGLAB_API_BASE="${NEXTGLAB_API_BASE:-${NGL_API_BASE:-http://127.0.0.1:8000}}"
export PYTHONPATH="${ROOT}/backend:${PYTHONPATH:-}"
exec python "${ROOT}/scripts/ngl_testing_mcp.py"
