#!/usr/bin/env bash
# Install required NextGLab toolkit dependencies when missing.
# Sourced/called by bootstrap + start scripts so the product comes up by default.
set -euo pipefail

NGL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$NGL_ROOT"

ok() { echo "[OK]  $*"; }
info() { echo "[..] $*"; }
fail() { echo "[ERR] $*" >&2; return 1; }

ngl_have_sudo() {
  command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null
}

ngl_apt_install() {
  local pkgs=("$@")
  if ! command -v apt-get >/dev/null 2>&1; then
    return 1
  fi
  if ngl_have_sudo; then
    info "apt-get install ${pkgs[*]}"
    sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${pkgs[@]}" >/dev/null
    return $?
  fi
  return 1
}

ngl_ensure_python() {
  if ! command -v python3 >/dev/null 2>&1; then
    ngl_apt_install python3 python3-venv python3-pip || fail "Python 3.10+ required"
  fi
  # venv module
  if ! python3 -c "import venv" 2>/dev/null; then
    ngl_apt_install python3-venv python3-pip || fail "python3-venv required (apt install python3-venv)"
  fi
  ok "Python $(python3 -c 'import sys; print("%d.%d"%sys.version_info[:2])')"
}

ngl_ensure_venv_and_pip() {
  if [[ ! -x .venv/bin/python ]]; then
    info "Creating .venv and installing Python package (incl. [pcap])…"
    python3 -m venv .venv
  fi
  # shellcheck disable=SC1091
  source .venv/bin/activate
  pip install -U pip >/dev/null
  if ! pip install -e ".[pcap]" >/dev/null; then
    info "pcap extra failed; installing core package"
    pip install -e . >/dev/null
  fi
  if python -c "import fastapi, litellm, yaml" 2>/dev/null; then
    ok "Python package (fastapi/litellm) in .venv"
  else
    fail "Core Python packages missing after pip install"
  fi
  if python -c "import pyshark" 2>/dev/null; then
    ok "pyshark ([pcap] extra)"
  else
    info "pyshark still missing — PCAP ingest limited until: pip install -e '.[pcap]'"
  fi
}

ngl_ensure_node_dashboard() {
  if ! command -v node >/dev/null 2>&1; then
    fail "Node.js 20+ required for the dashboard"
  fi
  ok "Node $(node -v)"
  if [[ ! -d dashboard/node_modules ]]; then
    info "Installing dashboard npm dependencies…"
    if command -v pnpm >/dev/null 2>&1; then
      (cd dashboard && pnpm install)
    elif command -v npm >/dev/null 2>&1; then
      (cd dashboard && npm install --no-fund --no-audit)
    else
      fail "npm or pnpm required for the dashboard"
    fi
  fi
  [[ -d dashboard/node_modules ]] || fail "dashboard/node_modules missing"
  ok "dashboard dependencies"
}

ngl_ensure_tshark() {
  if command -v tshark >/dev/null 2>&1; then
    ok "tshark ($(command -v tshark))"
    return 0
  fi
  info "Installing tshark (Wireshark CLI)…"
  if ngl_apt_install tshark wireshark-common; then
    ok "tshark installed"
    return 0
  fi
  info "Could not auto-install tshark — install Wireshark CLI for PCAP ingest"
  return 0
}

ngl_ensure_opencode() {
  export PATH="${HOME}/.opencode/bin:${PATH}"
  if command -v opencode >/dev/null 2>&1; then
    ok "OpenCode $(opencode --version 2>/dev/null | head -1)"
    return 0
  fi
  info "Installing OpenCode Agent CLI (required)…"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL https://opencode.ai/v2/install | bash
    export PATH="${HOME}/.opencode/bin:${PATH}"
  elif command -v npm >/dev/null 2>&1; then
    npm install -g @opencode/cli@latest
  else
    fail "Cannot install OpenCode — need curl or npm"
  fi
  if command -v opencode >/dev/null 2>&1; then
    ok "OpenCode $(opencode --version 2>/dev/null | head -1)"
  else
    fail "OpenCode still missing after install — Agent is required"
  fi
}

ngl_ensure_configs() {
  mkdir -p data/{faiss,exports,logs,runs,uploads} sut/captures workspace
  [[ -f .env ]] || { cp .env.example .env; info "Created .env from .env.example — set DEEPSEEK_API_KEY / LLM keys"; }
  [[ -f config/toolkit.yaml ]] || cp config/toolkit.example.yaml config/toolkit.yaml
  [[ -f config/litellm-config.json ]] || cp config/litellm-config.example.json config/litellm-config.json
  ok "config/.env scaffold"
}

ngl_ensure_deps() {
  echo "Ensuring NextGLab required dependencies…"
  ngl_ensure_python
  ngl_ensure_venv_and_pip
  ngl_ensure_node_dashboard
  ngl_ensure_tshark
  ngl_ensure_opencode
  ngl_ensure_configs
  echo "Dependencies ready."
}

# Run when executed; no-op export when sourced after defining functions.
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  ngl_ensure_deps
fi
