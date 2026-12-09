$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "NextGLab Testing Toolkit — environment check"
Write-Host ("=" * 56)
Write-Host "Product mode: Agent + SUT + captures + Val must all be wired."

function Ok($msg) { Write-Host "[OK]  $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "[!!]  $msg" -ForegroundColor Yellow }
function Bad($msg) { Write-Host "[MISSING] $msg" -ForegroundColor Red }

$fail = 0

# Python
$py = $null
if (Test-Path ".\.venv\Scripts\python.exe") {
  $py = ".\.venv\Scripts\python.exe"
  Ok "venv Python: $(& $py -c 'import sys; print(sys.version.split()[0])')"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
  $py = "python"
  Ok "system Python: $(python -c 'import sys; print(sys.version.split()[0])')"
  Warn "No .venv yet — run .\scripts\bootstrap.ps1"
} else {
  Bad "Python 3.10+ not found"
  $fail++
}

$hasPyShark = $false
if ($py) {
  & $py -c "import fastapi, litellm, yaml" 2>$null
  if ($LASTEXITCODE -eq 0) { Ok "Core Python packages (fastapi, litellm, pyyaml)" }
  else { Bad "Core Python packages missing — run .\scripts\bootstrap.ps1"; $fail++ }

  & $py -c "import pyshark" 2>$null
  $hasPyShark = ($LASTEXITCODE -eq 0)
}

# Node
if (Get-Command node -ErrorAction SilentlyContinue) {
  Ok "Node.js $(node -v)"
} else {
  Bad "Node.js 20+ not found (dashboard / Agent UI)"
  $fail++
}
if (Get-Command pnpm -ErrorAction SilentlyContinue) {
  Ok "pnpm $(pnpm -v)"
} elseif (Get-Command npm -ErrorAction SilentlyContinue) {
  Ok "npm $(npm -v)"
} else {
  Bad "npm or pnpm not found"
  $fail++
}
if (Test-Path ".\dashboard\node_modules") {
  Ok "dashboard/node_modules present"
} else {
  Bad "dashboard deps not installed — run .\scripts\bootstrap.ps1"
  $fail++
}

# Config (required for a working product)
if (Test-Path ".\.env") { Ok ".env present" } else { Bad ".env missing — copy .env.example and set LLM + agent URL"; $fail++ }
if (Test-Path ".\config\toolkit.yaml") { Ok "config/toolkit.yaml present" } else { Bad "toolkit.yaml missing — copy config/toolkit.example.yaml"; $fail++ }
if (Test-Path ".\config\litellm-config.json") { Ok "config/litellm-config.json present" } else { Bad "litellm-config.json missing — copy the example and set model/key"; $fail++ }

# PCAP tooling — required for agent collect/ingest of lab dumps
$tshark = Get-Command tshark -ErrorAction SilentlyContinue
if ($tshark) {
  Ok "tshark on PATH ($($tshark.Source))"
} else {
  Bad "tshark not on PATH — install Wireshark CLI tools (required for PCAP ingest)"
  $fail++
}
if ($hasPyShark) {
  Ok "pyshark installed ([pcap] extra)"
} else {
  Bad "pyshark missing — run: .\.venv\Scripts\pip.exe install -e `".[pcap]`""
  $fail++
}

# Agent runtime — required for agent-first product loop
if (Get-Command opencode -ErrorAction SilentlyContinue) {
  Ok "Agent CLI on PATH"
} else {
  Bad "Agent CLI not on PATH — install and configure the agent runtime (.env OPENCODE_*); Agent must reach toolkit MCP/API"
  $fail++
}

# Toolkit MCP inside the running agent runtime
$ocUrl = if ($env:OPENCODE_BASE_URL) { $env:OPENCODE_BASE_URL } else { "http://127.0.0.1:4096" }
$ocPw = $env:OPENCODE_PASSWORD
if (-not $ocPw -and (Test-Path ".\.env")) {
  $pwLine = Select-String -Path ".\.env" -Pattern '^OPENCODE_PASSWORD=(.*)$' | Select-Object -First 1
  if ($pwLine) { $ocPw = $pwLine.Matches[0].Groups[1].Value }
}
try {
  $headers = @{}
  if ($ocPw) {
    $headers["Authorization"] = "Basic " + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("opencode:$ocPw"))
  }
  $mcp = Invoke-RestMethod -Uri ($ocUrl.TrimEnd('/') + "/api/mcp") -Headers $headers -TimeoutSec 3
  $srv = @($mcp.data) | Where-Object { $_.name -eq "nextglab-testing" } | Select-Object -First 1
  if ($srv -and $srv.status.status -eq "connected") {
    Ok "Agent toolkit tools (nextglab-testing MCP) connected"
  } else {
    Bad "Agent toolkit tools (nextglab-testing MCP) not connected: $($srv.status | ConvertTo-Json -Compress)"
    $fail++
  }
} catch {
  Warn "Agent runtime not running at $ocUrl — cannot check toolkit tools (re-run doctor after start)"
}

# Soft check: sut.root configured (connection is runtime)
if (Test-Path ".\config\toolkit.yaml") {
  $sutLine = Select-String -Path ".\config\toolkit.yaml" -Pattern '^\s*root:' | Select-Object -First 1
  if ($sutLine) { Ok "toolkit.yaml has sut.root — Connect SUT in the UI before asking the agent to collect logs" }
}

Write-Host ("=" * 56)
if ($fail -gt 0) {
  Write-Host "Doctor found $fail required gap(s). The Agent cannot run named cases end-to-end until these are fixed." -ForegroundColor Red
  exit 1
}
Write-Host "Required pieces look OK. Start agent runtime + .\scripts\start_stack.ps1, then Connect SUT."
exit 0
