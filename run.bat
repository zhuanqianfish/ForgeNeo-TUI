@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   ForgeUI Neo TUI
echo ============================================

echo [1/2] Checking dependencies ...
python install.py
if errorlevel 1 (
    echo.
    echo Dependency install failed. Run: pip install -r requirements.txt
    pause
    exit /b 1
)

echo [2/2] Starting TUI ...
python TUI.py

endlocal
