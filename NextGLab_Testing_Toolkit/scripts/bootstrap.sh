#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -U pip
pip install -e .

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

mkdir -p data/{faiss,exports,logs,runs,uploads}
if [[ ! -f config/litellm-config.json ]]; then
  cp config/litellm-config.example.json config/litellm-config.json
fi

if command -v pnpm >/dev/null 2>&1; then
  (cd dashboard && pnpm install)
elif command -v npm >/dev/null 2>&1; then
  (cd dashboard && npm install)
else
  echo "Install Node 20+ and pnpm/npm for the dashboard"
fi

if ! command -v opencode >/dev/null 2>&1; then
  echo "WARN: opencode CLI not on PATH — install OpenCode for the Agent Window"
fi

echo "Bootstrap complete. Next: ./scripts/start_stack.sh"
