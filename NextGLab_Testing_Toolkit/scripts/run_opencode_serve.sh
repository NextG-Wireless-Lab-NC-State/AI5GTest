#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

HOST="${OPENCODE_HOST:-127.0.0.1}"
PORT="${OPENCODE_PORT:-4096}"
export OPENCODE_BASE_URL="${OPENCODE_BASE_URL:-http://${HOST}:${PORT}}"
export AGENT_BACKEND="${AGENT_BACKEND:-opencode}"
export OPENCODE_AGENT="${OPENCODE_AGENT:-nextglab-testing}"

mkdir -p data/runs
LOG="data/runs/agent.log"

# Upsert a few keys in .env if present
if [[ -f .env ]]; then
  for kv in \
    "OPENCODE_BASE_URL=${OPENCODE_BASE_URL}" \
    "AGENT_BACKEND=opencode" \
    "OPENCODE_AGENT=${OPENCODE_AGENT}"; do
    key="${kv%%=*}"
    if grep -q "^${key}=" .env 2>/dev/null; then
      sed -i.bak "s|^${key}=.*|${kv}|" .env && rm -f .env.bak
    else
      echo "${kv}" >> .env
    fi
  done
fi

if ! command -v opencode >/dev/null 2>&1; then
  echo "opencode not found on PATH" >&2
  exit 1
fi

echo "Starting OpenCode serve on ${OPENCODE_BASE_URL} (log: ${LOG})"
exec opencode serve --hostname "${HOST}" --port "${PORT}" 2>&1 | tee -a "${LOG}"
