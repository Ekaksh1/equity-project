@echo off
REM Convenience script for Windows users
REM This script launches the unified entry point

echo ==================================================
echo           EQUITY ANALYSIS APPLICATION
echo ==================================================
echo.

REM Check if Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python not found in PATH
    echo Please install Python or add it to your PATH
    pause
    exit /b 1
)

REM Default to GUI mode if no arguments
if "%~1"=="" (
    echo 🚀 Launching GUI Dashboard...
    python run.py --mode gui
) else (
    REM Pass all arguments to run.py
    echo 🚀 Launching with arguments: %*
    python run.py %*
)

REM Keep window open if there was an error
if errorlevel 1 (
    echo.
    echo ❌ Application failed to start
    pause
)
