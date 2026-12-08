@echo off
setlocal enabledelayedexpansion

REM ==============================================================================
REM TANGO HFT ENGINE -- AUTOMATED WATCHDOG CONTROLLER (WINDOWS)
REM ==============================================================================

set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
cd /d "%ROOT_DIR%"

set "COMMAND=%~1"
if "%COMMAND%"=="" set "COMMAND=check"
set "PORT=%~2"
if "%PORT%"=="" set "PORT=8000"

if exist "%ROOT_DIR%\.venv\Scripts\python.exe" (
    set "PY_CMD=%ROOT_DIR%\.venv\Scripts\python.exe"
) else (
    set "PY_CMD=python"
)

if "%COMMAND%"=="check" (
    "%PY_CMD%" "%ROOT_DIR%\scripts\watchdog.py" --port %PORT% --once
    exit /b %ERRORLEVEL%
)

if "%COMMAND%"=="start" (
    echo [STARTING] Launching Tango Automated Watchdog in background...
    start /B "" "%PY_CMD%" "%ROOT_DIR%\scripts\watchdog.py" --port %PORT% --interval 3.0
    echo [SUCCESS] Watchdog daemon launched.
    exit /b 0
)

if "%COMMAND%"=="status" (
    "%PY_CMD%" "%ROOT_DIR%\scripts\watchdog.py" --port %PORT% --once
    exit /b 0
)

echo Usage: %~nx0 {check^|start^|status} [port]
exit /b 1
