@echo off
REM Convenience script for Windows users
REM This script launches the unified entry point

echo ==================================================
echo           EQUITY ANALYSIS APPLICATION
echo ==================================================
echo.

REM Paths are relative to this script, so it works from any folder
set "RUN_PY=%~dp0..\run.py"
set "PYTHON=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

REM Check if Python is available
"%PYTHON%" --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python not found in .venv or PATH
    echo Please install Python or add it to your PATH
    pause
    exit /b 1
)

REM Default to GUI mode if no arguments
if "%~1"=="" (
    echo 🚀 Launching GUI Dashboard...
    "%PYTHON%" "%RUN_PY%" --mode gui
) else (
    REM Pass all arguments to run.py
    echo 🚀 Launching with arguments: %*
    "%PYTHON%" "%RUN_PY%" %*
)

REM Keep window open if there was an error
if errorlevel 1 (
    echo.
    echo ❌ Application failed to start
    pause
)
