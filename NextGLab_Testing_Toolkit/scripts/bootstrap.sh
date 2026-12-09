#!/usr/bin/env bash
# Bootstrap = ensure required deps by default, then doctor.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "Bootstrapping NextGLab Testing Toolkit…"
echo "Required pieces are installed automatically when possible (Python venv, dashboard, OpenCode, tshark)."

chmod +x "$ROOT/scripts/ensure_deps.sh" "$ROOT/scripts/doctor.sh" 2>/dev/null || true
# shellcheck disable=SC1091
source "$ROOT/scripts/ensure_deps.sh"
ngl_ensure_deps

echo ""
echo "Bootstrap complete."
echo "  1. Edit .env (LLM / DEEPSEEK_API_KEY / OPENCODE_*)"
echo "  2. ./scripts/doctor.sh"
echo "  3. ./scripts/start_stack.sh   # or ./scripts/start_testing.sh"
"$ROOT/scripts/doctor.sh" || true
