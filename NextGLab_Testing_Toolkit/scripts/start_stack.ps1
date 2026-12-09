$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$envFile = Join-Path $Root ".env"
if (Test-Path $envFile) {
  Get-Content $envFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#")) { return }
    $i = $line.IndexOf("=")
    if ($i -lt 1) { return }
    $name = $line.Substring(0, $i).Trim()
    $val = $line.Substring($i + 1).Trim()
    if (-not [string]::IsNullOrWhiteSpace($name)) {
      Set-Item -Path "Env:$name" -Value $val
    }
  }
}

$env:PYTHONPATH = Join-Path $Root "backend"
$env:AI5G_LLM_BACKEND = if ($env:AI5G_LLM_BACKEND) { $env:AI5G_LLM_BACKEND } else { "litellm" }

$ocBin = Join-Path $env:USERPROFILE ".opencode\bin"
if (Test-Path $ocBin) { $env:Path = "$ocBin;$env:Path" }
if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
  Write-Host "Installing OpenCode Agent CLI (required)…"
  if (Get-Command npm -ErrorAction SilentlyContinue) {
    npm install -g @opencode/cli@latest
  } else {
    throw "OpenCode not on PATH — Agent is required. Install: npm i -g @opencode/cli"
  }
}
if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
  throw "OpenCode still missing after install — Agent is required."
}

@("faiss", "exports", "logs", "runs", "uploads") | ForEach-Object {
  New-Item -ItemType Directory -Force -Path (Join-Path "data" $_) | Out-Null
}

$py = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

Write-Host "Starting API on :8000…"
Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "ngl.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend" -WorkingDirectory $Root

if (Test-Path "dashboard\node_modules") {
  Write-Host "Starting dashboard on :5173…"
  $npm = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } else { "npm" }
  Start-Process -FilePath $npm -ArgumentList "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173" -WorkingDirectory (Join-Path $Root "dashboard")
} else {
  Write-Warning "dashboard deps missing — run bootstrap first"
}

Write-Host "Starting OpenCode on :4096…"
Start-Process -FilePath "powershell" -ArgumentList "-File", (Join-Path $Root "scripts\run_opencode_serve.ps1") -WorkingDirectory $Root

Start-Sleep -Seconds 2
try {
  Invoke-RestMethod http://127.0.0.1:8000/api/env/connection | ConvertTo-Json -Depth 6
} catch {
  Write-Warning "API not ready yet: $_"
}

Write-Host "Dashboard: http://127.0.0.1:5173/"
Write-Host "API:       http://127.0.0.1:8000/health"
