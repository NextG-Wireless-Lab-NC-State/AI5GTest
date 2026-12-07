$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$HostName = if ($env:OPENCODE_HOST) { $env:OPENCODE_HOST } else { "127.0.0.1" }
$Port = if ($env:OPENCODE_PORT) { $env:OPENCODE_PORT } else { "4096" }
$env:OPENCODE_BASE_URL = if ($env:OPENCODE_BASE_URL) { $env:OPENCODE_BASE_URL } else { "http://${HostName}:${Port}" }
$env:AGENT_BACKEND = "opencode"
$env:OPENCODE_AGENT = if ($env:OPENCODE_AGENT) { $env:OPENCODE_AGENT } else { "nextglab-testing" }

New-Item -ItemType Directory -Force -Path "data\runs" | Out-Null
$Log = "data\runs\agent.log"

if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
  throw "opencode not found on PATH"
}

Write-Host "Starting OpenCode serve on $($env:OPENCODE_BASE_URL)"
opencode serve --hostname $HostName --port $Port 2>&1 | Tee-Object -FilePath $Log -Append
