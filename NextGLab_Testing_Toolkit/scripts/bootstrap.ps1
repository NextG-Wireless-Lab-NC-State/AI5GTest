$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Bootstrapping NextGLab Testing Toolkit…"
Write-Host "Required: Python 3.10+, Node 20+, Wireshark tshark, agent runtime, LLM gateway, SUT path (see README)."

$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pyCmd) {
  throw "Python not found on PATH. Install Python 3.10+ then re-run bootstrap."
}

python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -U pip
& .\.venv\Scripts\pip.exe install -e ".[pcap]"
if ($LASTEXITCODE -ne 0) {
  Write-Warning "pip install -e .[pcap] failed; installing core only"
  & .\.venv\Scripts\pip.exe install -e .
}

if (-not (Test-Path .env)) {
  Copy-Item .env.example .env
  Write-Host "Created .env from .env.example — edit LLM / agent settings"
}

@("faiss", "exports", "logs", "runs", "uploads") | ForEach-Object {
  New-Item -ItemType Directory -Force -Path (Join-Path "data" $_) | Out-Null
}
if (-not (Test-Path "config\toolkit.yaml")) {
  Copy-Item "config\toolkit.example.yaml" "config\toolkit.yaml"
}
if (-not (Test-Path "config\litellm-config.json")) {
  Copy-Item "config\litellm-config.example.json" "config\litellm-config.json"
}

Push-Location dashboard
if (Get-Command pnpm -ErrorAction SilentlyContinue) {
  pnpm install
} elseif (Get-Command npm -ErrorAction SilentlyContinue) {
  npm install
} else {
  Write-Warning "Install Node 20+ and pnpm/npm for the dashboard"
}
Pop-Location

if (-not (Get-Command tshark -ErrorAction SilentlyContinue)) {
  Write-Warning "REQUIRED: tshark not on PATH — install Wireshark CLI tools. Doctor will fail until fixed."
}

# Agent runtime is required — install OpenCode if missing.
$ocBin = Join-Path $env:USERPROFILE ".opencode\bin"
if (Test-Path $ocBin) {
  $env:Path = "$ocBin;$env:Path"
}
if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
  Write-Host "Installing OpenCode Agent CLI (required)…"
  if (Get-Command npm -ErrorAction SilentlyContinue) {
    npm install -g @opencode/cli@latest
  } elseif (Get-Command curl.exe -ErrorAction SilentlyContinue) {
    curl.exe -fsSL https://opencode.ai/v2/install | bash
    if (Test-Path $ocBin) { $env:Path = "$ocBin;$env:Path" }
  } else {
    Write-Warning "Cannot install OpenCode automatically — install from https://opencode.ai (npm i -g @opencode/cli)."
  }
}
if (Get-Command opencode -ErrorAction SilentlyContinue) {
  Write-Host "OpenCode: $(opencode --version) ($(Get-Command opencode).Source)"
} else {
  Write-Warning "REQUIRED: OpenCode still missing — Agent chat will not work until installed."
}

Write-Host ""
Write-Host "Bootstrap complete."
Write-Host "  1. Edit .env and config/litellm-config.json (and toolkit.yaml sut.root)"
Write-Host "  2. .\scripts\doctor.ps1"
Write-Host "  3. .\scripts\start_stack.ps1"
try { & "$PSScriptRoot\doctor.ps1" } catch { Write-Warning "Doctor reported gaps — fix before start_stack." }
