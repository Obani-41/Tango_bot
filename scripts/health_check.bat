@echo off
setlocal enabledelayedexpansion

REM ==============================================================================
REM TANGO HFT ENGINE -- AUTOMATED HEALTH & INTEGRITY DIAGNOSTIC PROBE (WINDOWS)
REM ==============================================================================
REM Exit codes:
REM   0 = HEALTHY (All checks passed)
REM   1 = WARNING / DEGRADED (Non-fatal warning)
REM   2 = CRITICAL / DEAD (Server unresponsive, immediate restart required)
REM ==============================================================================

set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
set "SERVER_PORT=%~1"
if "%SERVER_PORT%"=="" set "SERVER_PORT=8000"
set "HOST=%~2"
if "%HOST%"=="" set "HOST=127.0.0.1"

set "ERRORS=0"
set "WARNINGS=0"
set "DETAILS=All checks passed"

if exist "%ROOT_DIR%\.venv\Scripts\python.exe" (
    set "PY_CMD=%ROOT_DIR%\.venv\Scripts\python.exe"
) else (
    set "PY_CMD=python"
)

REM 1. Check Native DLL / .so binaries
if not exist "%ROOT_DIR%\tango\cpp\libfast_hft.so" (
    if not exist "%ROOT_DIR%\tango\cpp\libfast_hft.dll" (
        set /a WARNINGS+=1
        set "DETAILS=Native C++ binary missing"
    )
)

REM 2. Run Database quick_check
"%PY_CMD%" -c "import sqlite3, os; path=os.path.join(r'%ROOT_DIR%', 'tango', 'tango_store.db'); conn=sqlite3.connect(path); res=conn.execute('PRAGMA quick_check;').fetchone()[0]; exit(0 if res=='ok' else 1)" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    set /a ERRORS+=1
    set "DETAILS=SQLite database integrity check failed"
)

REM 3. Check HTTP Telemetry Liveness
powershell -Command "try { $r = Invoke-RestMethod -Uri 'http://%HOST%:%SERVER_PORT%/api/v1/system/telemetry' -TimeoutSec 2; if ($r.status -eq 'HEALTHY') { exit 0 } else { exit 1 } } catch { exit 2 }" >nul 2>&1
set "CURL_RES=%ERRORLEVEL%"
if %CURL_RES% EQU 2 (
    set /a ERRORS+=1
    set "DETAILS=HTTP API unresponsive on port %SERVER_PORT%"
) else if %CURL_RES% EQU 1 (
    set /a WARNINGS+=1
    set "DETAILS=API reported degraded status"
)

REM Determine Exit Code
if %ERRORS% GTR 0 (
    set "OVERALL_STATUS=CRITICAL"
    set "FINAL_CODE=2"
) else if %WARNINGS% GTR 0 (
    set "OVERALL_STATUS=DEGRADED"
    set "FINAL_CODE=1"
) else (
    set "OVERALL_STATUS=HEALTHY"
    set "FINAL_CODE=0"
)

echo {"status": "%OVERALL_STATUS%", "exit_code": %FINAL_CODE%, "errors_count": %ERRORS%, "warnings_count": %WARNINGS%, "port": %SERVER_PORT%, "details": "%DETAILS%"}
exit /b %FINAL_CODE%
