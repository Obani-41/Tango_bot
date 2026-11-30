@echo off
REM ==============================================================================
REM TANGO HFT ENGINE — WINDOWS PRODUCTION LAUNCHER (SELF-BOOTSTRAPPING)
REM ==============================================================================
REM Automatically sets up .venv and installs dependencies if not present,
REM ensures native .so/.dll acceleration binaries are compiled, and launches.
REM ==============================================================================

set HOST=%1
if "%HOST%"=="" set HOST=0.0.0.0
set PORT=%2
if "%PORT%"=="" set PORT=8000

echo ==========================================================
echo          TANGO HFT ENGINE — WINDOWS LAUNCHER
echo ==========================================================

REM 1. Auto-bootstrap Virtual Environment if missing
if not exist ".venv\Scripts\activate.bat" (
    echo [AUTO-SETUP] Virtual environment not detected. Creating .venv ...
    python -m venv .venv
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    python scripts\build_c_extensions.py
) else (
    echo [OK] Activating virtual environment: .venv
    call .venv\Scripts\activate.bat
)

REM 2. Ensure all dependencies and .so/.dll acceleration binaries exist
python scripts\ensure_dependencies.py

set PYTHONPATH=.
set PYTHONOPTIMIZE=2
set TANGO_DB_PATH=tango\tango_store.db

echo [OK] Launching Tango on http://%HOST%:%PORT% ...
python -O tango\main.py %PORT%
