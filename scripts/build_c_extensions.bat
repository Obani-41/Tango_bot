@echo off
setlocal enabledelayedexpansion

REM ==============================================================================
REM Tango HFT Engine - C++ Native Extensions Build Script (Windows)
REM ==============================================================================

set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
cd /d "%ROOT_DIR%"

if exist "%ROOT_DIR%\.venv\Scripts\python.exe" (
    set "PY_CMD=%ROOT_DIR%\.venv\Scripts\python.exe"
) else (
    set "PY_CMD=python"
)

echo ==================================================================
echo   TANGO HFT ENGINE -- COMPILING NATIVE EXTENSIONS (WINDOWS)
echo ==================================================================

"%PY_CMD%" "%ROOT_DIR%\scripts\build_c_extensions.py"
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Native C++ extension build failed with code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo [SUCCESS] Native C++ extensions ready.
exit /b 0
