@echo off
REM ============================================
REM ForgeUI Neo TUI - Windows Build Script
REM ============================================

echo ============================================
echo   ForgeUI Neo TUI - Build Windows EXE
echo ============================================
echo.

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.10+
    pause
    exit /b 1
)

REM Install dependencies
echo [1/4] Installing dependencies...
pip install -r requirements.txt pyinstaller --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)
echo [OK] Dependencies installed.
echo.

REM Clean old build files
echo [2/4] Cleaning old build files...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist ForgeUI-Neo-TUI.spec del /q ForgeUI-Neo-TUI.spec
echo [OK] Cleaned.
echo.

REM Build with PyInstaller
echo [3/4] Building EXE with PyInstaller...
pyinstaller build.spec --noconfirm
if errorlevel 1 (
    echo [ERROR] Build failed.
    pause
    exit /b 1
)
echo [OK] Build complete.
echo.

REM Done
echo [4/4] Done!
echo.
echo ============================================
echo   Build successful!
echo   EXE location: dist\ForgeUI-Neo-TUI.exe
echo ============================================
echo.
echo Usage:
echo   1. Copy dist\ForgeUI-Neo-TUI.exe to any folder
echo   2. Create .env file (copy from .env.example)
echo   3. Run ForgeUI-Neo-TUI.exe
echo.
pause
