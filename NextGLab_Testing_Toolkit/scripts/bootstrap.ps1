$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -U pip
& .\.venv\Scripts\pip.exe install -e .

if (-not (Test-Path .env)) {
  Copy-Item .env.example .env
  Write-Host "Created .env from .env.example"
}

@("faiss", "exports", "logs", "runs", "uploads") | ForEach-Object {
  New-Item -ItemType Directory -Force -Path (Join-Path "data" $_) | Out-Null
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

if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
  Write-Warning "opencode CLI not on PATH — install OpenCode for the Agent Window"
}

Write-Host "Bootstrap complete. Next: .\scripts\start_stack.ps1"
