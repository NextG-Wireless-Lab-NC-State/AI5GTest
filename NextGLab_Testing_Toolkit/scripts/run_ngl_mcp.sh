#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export NEXTGLAB_API_BASE="${NEXTGLAB_API_BASE:-${NGL_API_BASE:-http://127.0.0.1:8000}}"
export PYTHONPATH="${ROOT}/backend:${PYTHONPATH:-}"
if [[ -n "${NGL_MCP_PYTHON:-}" ]]; then
  PY="$NGL_MCP_PYTHON"
elif [[ -x "${ROOT}/.venv/bin/python" ]]; then
  PY="${ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PY=python3
else
  PY=python
fi
exec "$PY" "${ROOT}/scripts/ngl_testing_mcp.py"
