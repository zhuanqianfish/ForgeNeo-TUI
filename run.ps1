# ============================================
#   ForgeUI Neo TUI - Launcher (PowerShell)
# ============================================
$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

Write-Host "============================================"
Write-Host "  ForgeUI Neo TUI"
Write-Host "============================================"

Write-Host "[1/2] Checking dependencies ..."
python install.py
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "Dependency install failed. Run: pip install -r requirements.txt" -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit 1
}

Write-Host "[2/2] Starting TUI ..."
python TUI.py
