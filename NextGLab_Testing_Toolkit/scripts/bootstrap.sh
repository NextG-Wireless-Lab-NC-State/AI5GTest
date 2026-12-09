#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "Bootstrapping NextGLab Testing Toolkit…"
echo "Required: Python 3.10+, Node 20+, Wireshark tshark, agent runtime, LLM gateway, SUT path (see README)."

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: Python 3 not found. Install Python 3.10+ then re-run bootstrap." >&2
  exit 1
fi

python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -U pip
if ! pip install -e ".[pcap]"; then
  echo "WARN: pip install -e '.[pcap]' failed; installing core only"
  pip install -e .
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example — edit LLM / agent settings"
fi

mkdir -p data/{faiss,exports,logs,runs,uploads}
if [[ ! -f config/toolkit.yaml ]]; then
  cp config/toolkit.example.yaml config/toolkit.yaml
fi
if [[ ! -f config/litellm-config.json ]]; then
  cp config/litellm-config.example.json config/litellm-config.json
fi

if command -v pnpm >/dev/null 2>&1; then
  (cd dashboard && pnpm install)
elif command -v npm >/dev/null 2>&1; then
  (cd dashboard && npm install)
else
  echo "WARN: Install Node 20+ and pnpm/npm for the dashboard"
fi

if ! command -v tshark >/dev/null 2>&1; then
  echo "REQUIRED: tshark not on PATH — install Wireshark CLI tools. Doctor will fail until fixed."
fi

# Agent runtime is required for the product — install OpenCode if missing.
export PATH="${HOME}/.opencode/bin:${PATH}"
if ! command -v opencode >/dev/null 2>&1; then
  echo "Installing OpenCode Agent CLI (required)…"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL https://opencode.ai/v2/install | bash
    export PATH="${HOME}/.opencode/bin:${PATH}"
  elif command -v npm >/dev/null 2>&1; then
    npm install -g @opencode/cli@latest
  else
    echo "ERROR: cannot install OpenCode — need curl or npm." >&2
  fi
fi
if command -v opencode >/dev/null 2>&1; then
  echo "OpenCode: $(opencode --version 2>/dev/null | head -1) ($(command -v opencode))"
else
  echo "REQUIRED: OpenCode still missing — install from https://opencode.ai (curl -fsSL https://opencode.ai/v2/install | bash)."
fi

echo ""
echo "Bootstrap complete."
echo "  1. Edit .env and config/litellm-config.json (and toolkit.yaml sut.root)"
echo "  2. ./scripts/doctor.sh"
echo "  3. ./scripts/start_stack.sh"
chmod +x "$ROOT/scripts/doctor.sh" 2>/dev/null || true
"$ROOT/scripts/doctor.sh" || true
