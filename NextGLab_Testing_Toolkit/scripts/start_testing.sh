#!/usr/bin/env bash
# Opt-in testing mode: DeepSeek Chat preset + bundled SUT captures.
# Ensures required deps by default, then starts API + dashboard + OpenCode.
# Secrets stay in .env (never committed).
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

PRESET="$ROOT/config/testing/litellm-config.preset.json"
LOCAL_CFG="$ROOT/config/testing/litellm-config.local.json"
TOOLKIT_CFG="$ROOT/config/testing/toolkit.yaml"

[[ -f "$PRESET" ]] || { echo "ERROR: missing $PRESET" >&2; exit 1; }
[[ -f "$TOOLKIT_CFG" ]] || { echo "ERROR: missing $TOOLKIT_CFG" >&2; exit 1; }

KEY="${DEEPSEEK_API_KEY:-${LITELLM_API_KEY:-${LLM_API_KEY:-}}}"
if [[ -z "$KEY" ]]; then
  echo "ERROR: testing mode needs a DeepSeek API key in .env" >&2
  echo "  Set DEEPSEEK_API_KEY=... (local only — never commit). See config/testing/README.md" >&2
  exit 1
fi

cp "$PRESET" "$LOCAL_CFG"
python3 - "$LOCAL_CFG" <<'PY'
import json, sys
path = sys.argv[1]
data = json.loads(open(path, encoding="utf-8").read())
data.pop("_comment", None)
data.setdefault("llm", {})["api_key"] = None
open(path, "w", encoding="utf-8").write(json.dumps(data, indent=2) + "\n")
PY

export NGL_TOOLKIT_CONFIG="$TOOLKIT_CFG"
export LITELLM_CONFIG_PATH="$LOCAL_CFG"
export AI5G_LLM_BACKEND="${AI5G_LLM_BACKEND:-litellm}"
export LLM_BACKEND="${LLM_BACKEND:-litellm}"
export DEFAULT_LLM_MODEL="${DEFAULT_LLM_MODEL:-deepseek/deepseek-chat}"
export OPENCODE_MODEL="${OPENCODE_MODEL:-deepseek/deepseek-chat}"
export DEEPSEEK_API_KEY="$KEY"
export LITELLM_API_KEY="${LITELLM_API_KEY:-$KEY}"
# Prefer DeepSeek for testing; do not fall back to Google keys.
unset GEMINI_API_KEY GOOGLE_API_KEY || true
export PATH="${HOME}/.opencode/bin:${PATH}"
export PYTHONPATH="${ROOT}/backend:${PYTHONPATH:-}"

if [[ -z "${OPENCODE_PASSWORD:-}" ]]; then
  export OPENCODE_PASSWORD="ngl-testing-local"
  if [[ -f .env ]] && ! grep -q '^OPENCODE_PASSWORD=' .env; then
    echo "OPENCODE_PASSWORD=${OPENCODE_PASSWORD}" >> .env
  fi
fi

echo "=== NextGLab TESTING mode ==="
echo "  toolkit:  $NGL_TOOLKIT_CONFIG"
echo "  llm cfg:  $LITELLM_CONFIG_PATH"
echo "  val/gen:  $DEFAULT_LLM_MODEL"
echo "  agent:    $OPENCODE_MODEL ($(opencode --version 2>/dev/null | head -1))"
echo "  SUT:      ./sut/testing (pre-linked captures)"
echo "  key:      from env (not written to GitHub)"
echo ""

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

mcp_state=""
for _ in $(seq 1 30); do
  mcp_state="$(curl -s --max-time 2 -u "opencode:${OPENCODE_PASSWORD}" http://127.0.0.1:4096/api/mcp 2>/dev/null || true)"
  [[ "$mcp_state" == *'"status":"connected"'* || "$mcp_state" == *'"status":"failed"'* ]] && break
  sleep 1
done
if [[ "$mcp_state" != *'"nextglab-testing"'*'"status":"connected"'* ]]; then
  echo "" >&2
  echo "ERROR: Agent toolkit tools (nextglab-testing MCP) did not connect." >&2
  echo "  /api/mcp: ${mcp_state:-no response}" >&2
  echo "  The Agent cannot list cases or run validation without them. See data/runs/agent.log." >&2
  kill "$API_PID" "$UI_PID" "$OC_PID" 2>/dev/null || true
  exit 1
fi
echo "Agent tools: nextglab-testing MCP connected"
echo ""
echo "Dashboard: http://127.0.0.1:5173/"
echo "API:       http://127.0.0.1:8000/health"
echo "PIDs api=${API_PID} ui=${UI_PID} opencode=${OC_PID}"
echo "Normal (non-testing) start: ./scripts/start_stack.sh"
wait
