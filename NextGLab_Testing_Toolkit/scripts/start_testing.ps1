# Opt-in testing mode: Gemma 4 26B preset + bundled SUT captures.
# Does not replace start_stack.ps1. Secrets stay in .env (never committed).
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
    if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
      $val = $val.Substring(1, $val.Length - 2)
    }
    if (-not [string]::IsNullOrWhiteSpace($name)) {
      Set-Item -Path "Env:$name" -Value $val
    }
  }
}

$Preset = Join-Path $Root "config\testing\litellm-config.preset.json"
$LocalCfg = Join-Path $Root "config\testing\litellm-config.local.json"
$ToolkitCfg = Join-Path $Root "config\testing\toolkit.yaml"

if (-not (Test-Path $Preset)) { throw "Missing testing preset $Preset" }
if (-not (Test-Path $ToolkitCfg)) { throw "Missing $ToolkitCfg" }

$Key = $env:GEMINI_API_KEY
if (-not $Key) { $Key = $env:GOOGLE_API_KEY }
if (-not $Key) { $Key = $env:LITELLM_API_KEY }
if (-not $Key) { $Key = $env:LLM_API_KEY }
if (-not $Key) {
  throw @"
testing mode needs a Google AI Studio key in .env
  Set GEMINI_API_KEY=... (or LITELLM_API_KEY / LLM_API_KEY)
  The key is local-only — never commit it. See config/testing/README.md
"@
}

Copy-Item -Force $Preset $LocalCfg
$py = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
& $py -c @"
import json
path = r'''$LocalCfg'''
data = json.loads(open(path, encoding='utf-8').read())
data.pop('_comment', None)
data.setdefault('llm', {})['api_key'] = None
open(path, 'w', encoding='utf-8').write(json.dumps(data, indent=2) + '\n')
"@

$env:NGL_TOOLKIT_CONFIG = $ToolkitCfg
$env:LITELLM_CONFIG_PATH = $LocalCfg
$env:AI5G_LLM_BACKEND = if ($env:AI5G_LLM_BACKEND) { $env:AI5G_LLM_BACKEND } else { "litellm" }
$env:LLM_BACKEND = if ($env:LLM_BACKEND) { $env:LLM_BACKEND } else { "litellm" }
$env:DEFAULT_LLM_MODEL = if ($env:DEFAULT_LLM_MODEL) { $env:DEFAULT_LLM_MODEL } else { "gemini/gemma-4-26b-a4b-it" }
$env:OPENCODE_MODEL = if ($env:OPENCODE_MODEL) { $env:OPENCODE_MODEL } else { "gemini/gemma-4-26b-a4b-it" }
$env:GEMINI_API_KEY = $Key
if (-not $env:LITELLM_API_KEY) { $env:LITELLM_API_KEY = $Key }
$env:PYTHONPATH = Join-Path $Root "backend"

@("faiss", "exports", "logs", "runs", "uploads") | ForEach-Object {
  New-Item -ItemType Directory -Force -Path (Join-Path "data" $_) | Out-Null
}

Write-Host "=== NextGLab TESTING mode ==="
Write-Host "  toolkit:  $($env:NGL_TOOLKIT_CONFIG)"
Write-Host "  llm cfg:  $($env:LITELLM_CONFIG_PATH)"
Write-Host "  model:    $($env:DEFAULT_LLM_MODEL)"
Write-Host "  SUT:      ./sut/testing (pre-linked captures)"
Write-Host "  key:      from env (not written to GitHub)"
Write-Host ""

Write-Host "Starting API on :8000…"
Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "ngl.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend" -WorkingDirectory $Root

if (Test-Path "dashboard\node_modules") {
  Write-Host "Starting dashboard on :5173…"
  $npm = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } else { "npm" }
  Start-Process -FilePath $npm -ArgumentList "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173" -WorkingDirectory (Join-Path $Root "dashboard")
} else {
  Write-Warning "dashboard deps missing — run bootstrap first"
}

if (Get-Command opencode -ErrorAction SilentlyContinue) {
  Write-Host "Starting OpenCode on :4096…"
  Start-Process -FilePath "powershell" -ArgumentList "-File", (Join-Path $Root "scripts\run_opencode_serve.ps1") -WorkingDirectory $Root
} else {
  Write-Warning "opencode missing — Agent Window will be offline (Val/Debug/Settings still work)"
}

Start-Sleep -Seconds 2
try {
  Invoke-RestMethod http://127.0.0.1:8000/api/env/connection | ConvertTo-Json -Depth 6
} catch {
  Write-Warning "API not ready yet: $_"
}

Write-Host "Dashboard: http://127.0.0.1:5173/"
Write-Host "API:       http://127.0.0.1:8000/health"
Write-Host "Normal (non-testing) start: .\scripts\start_stack.ps1"
