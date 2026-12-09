# Bootstrap = ensure required deps by default, then doctor.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Bootstrapping NextGLab Testing Toolkit…"
Write-Host "Required pieces are installed automatically when possible (Python venv, dashboard, OpenCode, tshark)."

& "$PSScriptRoot\ensure_deps.ps1"

Write-Host ""
Write-Host "Bootstrap complete."
Write-Host "  1. Edit .env (LLM / DEEPSEEK_API_KEY / OPENCODE_*)"
Write-Host "  2. .\scripts\doctor.ps1"
Write-Host "  3. .\scripts\start_stack.ps1   # or .\scripts\start_testing.ps1"
try { & "$PSScriptRoot\doctor.ps1" } catch { Write-Warning "Doctor reported gaps — fix before start." }
