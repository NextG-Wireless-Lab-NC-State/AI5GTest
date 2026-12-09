# Opt-in testing mode — DeepSeek Chat preset + bundled SUT captures.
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

$Key = $env:DEEPSEEK_API_KEY
if (-not $Key) { $Key = $env:LITELLM_API_KEY }
if (-not $Key) { $Key = $env:LLM_API_KEY }
if (-not $Key) {
  throw "testing mode needs DEEPSEEK_API_KEY in .env (local only — never commit). See config/testing/README.md"
}

Copy-Item -Force $Preset $LocalCfg
$py = ".\.venv\Scripts\python.exe"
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
$env:DEFAULT_LLM_MODEL = if ($env:DEFAULT_LLM_MODEL) { $env:DEFAULT_LLM_MODEL } else { "deepseek/deepseek-chat" }
$env:OPENCODE_MODEL = if ($env:OPENCODE_MODEL) { $env:OPENCODE_MODEL } else { "deepseek/deepseek-chat" }
$env:DEEPSEEK_API_KEY = $Key
if (-not $env:LITELLM_API_KEY) { $env:LITELLM_API_KEY = $Key }
Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
Remove-Item Env:GOOGLE_API_KEY -ErrorAction SilentlyContinue
if (-not $env:OPENCODE_PASSWORD) { $env:OPENCODE_PASSWORD = "ngl-testing-local" }
$env:PYTHONPATH = Join-Path $Root "backend"
$ocBin = Join-Path $env:USERPROFILE ".opencode\bin"
if (Test-Path $ocBin) { $env:Path = "$ocBin;$env:Path" }

Write-Host "=== NextGLab TESTING mode ==="
Write-Host "  toolkit:  $($env:NGL_TOOLKIT_CONFIG)"
Write-Host "  llm cfg:  $($env:LITELLM_CONFIG_PATH)"
Write-Host "  val/gen:  $($env:DEFAULT_LLM_MODEL)"
Write-Host "  agent:    $($env:OPENCODE_MODEL) ($(opencode --version))"
Write-Host "  SUT:      ./sut/testing (pre-linked captures)"
Write-Host "  key:      from env (not written to GitHub)"
Write-Host ""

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

$ocHeaders = @{ Authorization = "Basic " + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("opencode:$($env:OPENCODE_PASSWORD)")) }
$mcpStatus = $null
for ($i = 0; $i -lt 30; $i++) {
  try {
    $mcp = Invoke-RestMethod -Uri "http://127.0.0.1:4096/api/mcp" -Headers $ocHeaders -TimeoutSec 2
    $srv = @($mcp.data) | Where-Object { $_.name -eq "nextglab-testing" } | Select-Object -First 1
    if ($srv) { $mcpStatus = $srv.status }
    if ($mcpStatus -and ($mcpStatus.status -eq "connected" -or $mcpStatus.status -eq "failed")) { break }
  } catch { }
  Start-Sleep -Seconds 1
}
if (-not $mcpStatus -or $mcpStatus.status -ne "connected") {
  throw "Agent toolkit tools (nextglab-testing MCP) did not connect: $($mcpStatus | ConvertTo-Json -Compress). See data\runs\agent.log."
}
Write-Host "Agent tools: nextglab-testing MCP connected"

Write-Host "Dashboard: http://127.0.0.1:5173/"
Write-Host "API:       http://127.0.0.1:8000/health"
Write-Host "Normal (non-testing) start: .\scripts\start_stack.ps1"
