#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

export PATH="${HOME}/.opencode/bin:${PATH}"
if ! command -v opencode >/dev/null 2>&1; then
  echo "Installing OpenCode Agent CLI (required)…"
  curl -fsSL https://opencode.ai/v2/install | bash
  export PATH="${HOME}/.opencode/bin:${PATH}"
fi
if ! command -v opencode >/dev/null 2>&1; then
  echo "ERROR: OpenCode not on PATH — Agent is required. Run bootstrap or: curl -fsSL https://opencode.ai/v2/install | bash" >&2
  exit 1
fi

mkdir -p data/{faiss,exports,logs,runs,uploads}
export PYTHONPATH="${ROOT}/backend:${PYTHONPATH:-}"
export AI5G_LLM_BACKEND="${AI5G_LLM_BACKEND:-litellm}"

echo "Starting API on :8000…"
uvicorn ngl.main:app --host 0.0.0.0 --port 8000 --app-dir backend &
API_PID=$!

if [[ -d dashboard/node_modules ]]; then
  echo "Starting dashboard on :5173…"
  (cd dashboard && npm run dev -- --host 0.0.0.0 --port 5173) &
  UI_PID=$!
else
  UI_PID=""
  echo "WARN: dashboard deps missing — run bootstrap first"
fi

echo "Starting OpenCode on :4096…"
./scripts/run_opencode_serve.sh &
OC_PID=$!

sleep 2
curl -s http://127.0.0.1:8000/api/env/connection | python3 -m json.tool || true
echo "Dashboard: http://127.0.0.1:5173/"
echo "API:       http://127.0.0.1:8000/health"
echo "PIDs api=${API_PID} ui=${UI_PID:-none} opencode=${OC_PID:-none}"
wait
