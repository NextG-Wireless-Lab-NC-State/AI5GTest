#!/usr/bin/env bash
# Start lab stack — ensures required deps by default first.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

chmod +x "$ROOT/scripts/ensure_deps.sh" 2>/dev/null || true
# shellcheck disable=SC1091
source "$ROOT/scripts/ensure_deps.sh"
ngl_ensure_deps

# shellcheck disable=SC1091
source .venv/bin/activate

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

export PATH="${HOME}/.opencode/bin:${PATH}"
export PYTHONPATH="${ROOT}/backend:${PYTHONPATH:-}"
export AI5G_LLM_BACKEND="${AI5G_LLM_BACKEND:-litellm}"

echo "Starting API on :8000…"
uvicorn ngl.main:app --host 0.0.0.0 --port 8000 --app-dir backend &
API_PID=$!

echo "Starting dashboard on :5173…"
(cd dashboard && npm run dev -- --host 0.0.0.0 --port 5173) &
UI_PID=$!

echo "Starting OpenCode on :4096…"
./scripts/run_opencode_serve.sh &
OC_PID=$!

sleep 2
curl -s http://127.0.0.1:8000/api/env/connection | python3 -m json.tool || true
echo "Dashboard: http://127.0.0.1:5173/"
echo "API:       http://127.0.0.1:8000/health"
echo "PIDs api=${API_PID} ui=${UI_PID} opencode=${OC_PID}"
wait
