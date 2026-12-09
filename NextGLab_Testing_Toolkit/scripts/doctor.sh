#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "NextGLab Testing Toolkit — environment check"
echo "========================================================"
echo "Product mode: Agent + SUT + captures + Val must all be wired."

ok() { echo "[OK]  $*"; }
warn() { echo "[!!]  $*"; }
bad() { echo "[MISSING] $*"; }

fail=0
has_pyshark=0

if [[ -x .venv/bin/python ]]; then
  PY=.venv/bin/python
  ok "venv Python: $($PY -c 'import sys; print(sys.version.split()[0])')"
elif command -v python3 >/dev/null 2>&1; then
  PY=python3
  ok "system Python: $($PY -c 'import sys; print(sys.version.split()[0])')"
  warn "No .venv yet — run ./scripts/bootstrap.sh"
else
  PY=""
  bad "Python 3.10+ not found"
  fail=$((fail + 1))
fi

if [[ -n "$PY" ]]; then
  if $PY -c "import fastapi, litellm, yaml" 2>/dev/null; then
    ok "Core Python packages (fastapi, litellm, pyyaml)"
  else
    bad "Core Python packages missing — run ./scripts/bootstrap.sh"
    fail=$((fail + 1))
  fi
  if $PY -c "import pyshark" 2>/dev/null; then
    has_pyshark=1
  fi
fi

if command -v node >/dev/null 2>&1; then
  ok "Node.js $(node -v)"
else
  bad "Node.js 20+ not found (dashboard / Agent UI)"
  fail=$((fail + 1))
fi
if command -v pnpm >/dev/null 2>&1; then
  ok "pnpm $(pnpm -v)"
elif command -v npm >/dev/null 2>&1; then
  ok "npm $(npm -v)"
else
  bad "npm or pnpm not found"
  fail=$((fail + 1))
fi
if [[ -d dashboard/node_modules ]]; then
  ok "dashboard/node_modules present"
else
  bad "dashboard deps not installed — run ./scripts/bootstrap.sh"
  fail=$((fail + 1))
fi

[[ -f .env ]] && ok ".env present" || { bad ".env missing — copy .env.example and set LLM + agent URL"; fail=$((fail + 1)); }
[[ -f config/toolkit.yaml ]] && ok "config/toolkit.yaml present" || { bad "toolkit.yaml missing — copy config/toolkit.example.yaml"; fail=$((fail + 1)); }
[[ -f config/litellm-config.json ]] && ok "config/litellm-config.json present" || { bad "litellm-config.json missing — copy the example and set model/key"; fail=$((fail + 1)); }

if command -v tshark >/dev/null 2>&1; then
  ok "tshark on PATH ($(command -v tshark))"
else
  bad "tshark not on PATH — install Wireshark CLI tools (required for PCAP ingest)"
  fail=$((fail + 1))
fi
if [[ "$has_pyshark" -eq 1 ]]; then
  ok "pyshark installed ([pcap] extra)"
else
  bad "pyshark missing — run: .venv/bin/pip install -e '.[pcap]'"
  fail=$((fail + 1))
fi

if command -v opencode >/dev/null 2>&1; then
  ok "Agent CLI on PATH"
else
  bad "Agent CLI not on PATH — install and configure the agent runtime (.env OPENCODE_*); Agent must reach toolkit MCP/API"
  fail=$((fail + 1))
fi

OC_URL="${OPENCODE_BASE_URL:-$(grep -E '^OPENCODE_BASE_URL=' .env 2>/dev/null | cut -d= -f2-)}"
OC_URL="${OC_URL:-http://127.0.0.1:4096}"
OC_PW="${OPENCODE_PASSWORD:-$(grep -E '^OPENCODE_PASSWORD=' .env 2>/dev/null | cut -d= -f2-)}"
mcp_json="$(curl -s --max-time 3 ${OC_PW:+-u "opencode:${OC_PW}"} "${OC_URL%/}/api/mcp" 2>/dev/null || true)"
if [[ -z "$mcp_json" ]]; then
  warn "Agent runtime not running at ${OC_URL} — cannot check toolkit tools (re-run doctor after start)"
elif [[ "$mcp_json" == *'"nextglab-testing"'*'"status":"connected"'* ]]; then
  ok "Agent toolkit tools (nextglab-testing MCP) connected"
else
  bad "Agent toolkit tools (nextglab-testing MCP) not connected: ${mcp_json:0:300}"
  fail=$((fail + 1))
fi

if [[ -f config/toolkit.yaml ]] && grep -qE '^\s*root:' config/toolkit.yaml; then
  ok "toolkit.yaml has sut.root — Connect SUT in the UI before asking the agent to collect logs"
fi

echo "========================================================"
if [[ "$fail" -gt 0 ]]; then
  echo "Doctor found $fail required gap(s). The Agent cannot run named cases end-to-end until these are fixed."
  exit 1
fi
echo "Required pieces look OK. Start agent runtime + ./scripts/start_stack.sh, then Connect SUT."
exit 0
