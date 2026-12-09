#!/usr/bin/env bash
# Opt-in testing mode: Gemma 4 26B preset + bundled SUT captures.
# Does not replace start_stack.sh. Secrets stay in .env (never committed).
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

PRESET="$ROOT/config/testing/litellm-config.preset.json"
LOCAL_CFG="$ROOT/config/testing/litellm-config.local.json"
TOOLKIT_CFG="$ROOT/config/testing/toolkit.yaml"

if [[ ! -f "$PRESET" ]]; then
  echo "ERROR: missing testing preset $PRESET" >&2
  exit 1
fi
if [[ ! -f "$TOOLKIT_CFG" ]]; then
  echo "ERROR: missing $TOOLKIT_CFG" >&2
  exit 1
fi

KEY="${GEMINI_API_KEY:-${GOOGLE_API_KEY:-${LITELLM_API_KEY:-${LLM_API_KEY:-}}}}"
if [[ -z "$KEY" ]]; then
  echo "ERROR: testing mode needs a Google AI Studio key in .env" >&2
  echo "  Set GEMINI_API_KEY=... (or LITELLM_API_KEY / LLM_API_KEY)" >&2
  echo "  The key is local-only — never commit it. See config/testing/README.md" >&2
  exit 1
fi

# Runtime LLM config (gitignored). Key stays in env, not in this file.
cp "$PRESET" "$LOCAL_CFG"
# Drop JSON comment field if present (harmless if left)
python3 - "$LOCAL_CFG" <<'PY'
import json, sys
path = sys.argv[1]
data = json.loads(open(path, encoding="utf-8").read())
data.pop("_comment", None)
llm = data.setdefault("llm", {})
llm["api_key"] = None  # always from env
open(path, "w", encoding="utf-8").write(json.dumps(data, indent=2) + "\n")
PY

export NGL_TOOLKIT_CONFIG="$TOOLKIT_CFG"
export LITELLM_CONFIG_PATH="$LOCAL_CFG"
export AI5G_LLM_BACKEND="${AI5G_LLM_BACKEND:-litellm}"
export LLM_BACKEND="${LLM_BACKEND:-litellm}"
# LiteLLM (Val/Gen) uses gemini/…; OpenCode catalog uses google/…
export DEFAULT_LLM_MODEL="${DEFAULT_LLM_MODEL:-gemini/gemma-4-26b-a4b-it}"
export OPENCODE_MODEL="${OPENCODE_MODEL:-google/gemma-4-26b-a4b-it}"
export GEMINI_API_KEY="$KEY"
export LITELLM_API_KEY="${LITELLM_API_KEY:-$KEY}"
export PATH="${HOME}/.opencode/bin:${PATH}"

# OpenCode is required for Agent chat — install if missing (same as bootstrap).
if ! command -v opencode >/dev/null 2>&1; then
  echo "Installing OpenCode Agent CLI (required for testing mode)…"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL https://opencode.ai/v2/install | bash
    export PATH="${HOME}/.opencode/bin:${PATH}"
  elif command -v npm >/dev/null 2>&1; then
    npm install -g @opencode/cli@latest
  fi
fi
if ! command -v opencode >/dev/null 2>&1; then
  echo "ERROR: OpenCode not on PATH after install attempt. Agent is required." >&2
  echo "  Install: curl -fsSL https://opencode.ai/v2/install | bash" >&2
  exit 1
fi
if [[ -z "${OPENCODE_PASSWORD:-}" ]]; then
  # Stable local password so the toolkit bridge can authenticate.
  export OPENCODE_PASSWORD="ngl-testing-local"
  if [[ -f .env ]] && ! grep -q '^OPENCODE_PASSWORD=' .env; then
    echo "OPENCODE_PASSWORD=${OPENCODE_PASSWORD}" >> .env
  fi
fi

mkdir -p data/{faiss,exports,logs,runs,uploads}
export PYTHONPATH="${ROOT}/backend:${PYTHONPATH:-}"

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
echo ""
echo "Dashboard: http://127.0.0.1:5173/"
echo "API:       http://127.0.0.1:8000/health"
echo "PIDs api=${API_PID} ui=${UI_PID:-none} opencode=${OC_PID:-none}"
echo "Normal (non-testing) start: ./scripts/start_stack.sh"
wait
