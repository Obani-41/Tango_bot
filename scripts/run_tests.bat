@echo off
REM ==============================================================================
REM TANGO HFT ENGINE — WINDOWS TEST SUITE RUNNER
REM ==============================================================================
REM Automatically bootstraps virtual environment, verifies dependencies & .so,
REM and executes the 23-test verification suite.
REM ==============================================================================

echo ==========================================================
echo    TANGO HFT ENGINE — RUNNING VERIFICATION SUITE (WINDOWS)
echo ==========================================================

REM 1. Activate or create .venv
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
) else (
    echo [AUTO-SETUP] Initializing Windows virtual environment ...
    call scripts\setup_env.bat
)

REM 2. Ensure dependencies & acceleration
python scripts\ensure_dependencies.py

set PYTHONPATH=.
pytest tango\tests\test_tango.py -v --tb=short

if %ERRORLEVEL% EQU 0 (
    echo ==========================================================
    echo [SUCCESS] All verification gates and unit tests passed cleanly.
    echo ==========================================================
) else (
    echo ==========================================================
    echo [FAILED] Some tests failed. Check log output above.
    echo ==========================================================
)
