# Start lab stack — ensures required deps by default first.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

& "$PSScriptRoot\ensure_deps.ps1"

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

$py = ".\.venv\Scripts\python.exe"

Write-Host "Starting API on :8000…"
Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "ngl.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend" -WorkingDirectory $Root

Write-Host "Starting dashboard on :5173…"
$npm = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } else { "npm" }
Start-Process -FilePath $npm -ArgumentList "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173" -WorkingDirectory (Join-Path $Root "dashboard")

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
