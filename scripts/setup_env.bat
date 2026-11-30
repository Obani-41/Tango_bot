@echo off
REM ==============================================================================
REM TANGO HFT ENGINE — VIRTUAL ENVIRONMENT SETUP (WINDOWS CMD)
REM ==============================================================================
REM Creates an isolated .venv to prevent dependency conflicts and compiles
REM native acceleration extensions (or configures pure-Python fallback).
REM ==============================================================================

echo ==========================================================
echo   TANGO HFT ENGINE — VIRTUAL ENVIRONMENT SETUP (WINDOWS)
echo ==========================================================

REM Check if Python is installed
python --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python not found in PATH. Please install Python 3.10+ from python.org
    exit /b 1
)

REM 1. Create Virtual Environment
if not exist ".venv" (
    echo [1/3] Creating isolated virtual environment in .venv ...
    python -m venv .venv
) else (
    echo [1/3] Virtual environment already exists at .venv
)

REM 2. Install Cross-Platform Dependencies
echo [2/3] Upgrading pip and installing cross-platform dependencies ...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

REM 3. Build Native Extensions (MSVC / MinGW or Pure-Python Fallback)
echo [3/3] Building native C++ acceleration engine ...
python scripts\build_c_extensions.py

echo ==========================================================
echo [SUCCESS] Windows environment setup complete!
echo To activate in your terminal:
echo     .venv\Scripts\activate
echo To start the server:
echo     scripts\start_prod.bat
echo ==========================================================
