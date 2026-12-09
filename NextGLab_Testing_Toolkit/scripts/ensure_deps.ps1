# Install required NextGLab toolkit dependencies when missing.
# Called by bootstrap + start scripts so the product comes up by default.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Ok([string]$msg) { Write-Host "[OK]  $msg" }
function Info([string]$msg) { Write-Host "[..] $msg" }

function Ensure-PythonVenvAndPip {
  $py = Get-Command python -ErrorAction SilentlyContinue
  if (-not $py) { throw "Python 3.10+ required on PATH" }
  Ok "Python $(& python -c 'import sys; print(\"%d.%d\" % sys.version_info[:2])')"
  if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Info "Creating .venv and installing Python package (incl. [pcap])…"
    python -m venv .venv
  }
  & .\.venv\Scripts\python.exe -m pip install -U pip | Out-Null
  & .\.venv\Scripts\pip.exe install -e ".[pcap]"
  if ($LASTEXITCODE -ne 0) {
    Info "pcap extra failed; installing core package"
    & .\.venv\Scripts\pip.exe install -e .
  }
  Ok "Python package in .venv"
}

function Ensure-NodeDashboard {
  if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js 20+ required for the dashboard"
  }
  Ok "Node $(node -v)"
  if (-not (Test-Path "dashboard\node_modules")) {
    Info "Installing dashboard npm dependencies…"
    Push-Location dashboard
    if (Get-Command pnpm -ErrorAction SilentlyContinue) { pnpm install }
    elseif (Get-Command npm -ErrorAction SilentlyContinue) { npm install --no-fund --no-audit }
    else { throw "npm or pnpm required for the dashboard" }
    Pop-Location
  }
  if (-not (Test-Path "dashboard\node_modules")) { throw "dashboard/node_modules missing" }
  Ok "dashboard dependencies"
}

function Ensure-Tshark {
  if (Get-Command tshark -ErrorAction SilentlyContinue) {
    Ok "tshark"
    return
  }
  Info "tshark not on PATH — install Wireshark CLI tools for PCAP ingest (winget/choco or wireshark.org)"
}

function Ensure-OpenCode {
  $ocBin = Join-Path $env:USERPROFILE ".opencode\bin"
  if (Test-Path $ocBin) { $env:Path = "$ocBin;$env:Path" }
  if (Get-Command opencode -ErrorAction SilentlyContinue) {
    Ok "OpenCode $(opencode --version)"
    return
  }
  Info "Installing OpenCode Agent CLI (required)…"
  if (Get-Command npm -ErrorAction SilentlyContinue) {
    npm install -g @opencode/cli@latest
  } else {
    throw "Cannot install OpenCode — need npm (npm i -g @opencode/cli)"
  }
  if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
    throw "OpenCode still missing after install — Agent is required"
  }
  Ok "OpenCode $(opencode --version)"
}

function Ensure-Configs {
  @("faiss", "exports", "logs", "runs", "uploads") | ForEach-Object {
    New-Item -ItemType Directory -Force -Path (Join-Path "data" $_) | Out-Null
  }
  New-Item -ItemType Directory -Force -Path "sut\captures" | Out-Null
  New-Item -ItemType Directory -Force -Path "workspace" | Out-Null
  if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Info "Created .env from .env.example — set DEEPSEEK_API_KEY / LLM keys"
  }
  if (-not (Test-Path "config\toolkit.yaml")) {
    Copy-Item "config\toolkit.example.yaml" "config\toolkit.yaml"
  }
  if (-not (Test-Path "config\litellm-config.json")) {
    Copy-Item "config\litellm-config.example.json" "config\litellm-config.json"
  }
  Ok "config/.env scaffold"
}

Write-Host "Ensuring NextGLab required dependencies…"
Ensure-PythonVenvAndPip
Ensure-NodeDashboard
Ensure-Tshark
Ensure-OpenCode
Ensure-Configs
Write-Host "Dependencies ready."
