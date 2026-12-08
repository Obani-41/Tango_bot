@echo off
setlocal enabledelayedexpansion

REM ==============================================================================
REM TANGO HFT QUANT ENGINE -- AUTOMATED DEPLOYMENT SCRIPT (WINDOWS)
REM ==============================================================================

set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
cd /d "%ROOT_DIR%"

echo ==================================================================
echo           TANGO HFT QUANT ENGINE -- AUTOMATED DEPLOYMENT (WIN)
echo ==================================================================

echo [1/4] Bootstrapping virtual environment and dependencies...
call "%SCRIPT_DIR%setup_env.bat"
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Environment setup failed.
    exit /b %ERRORLEVEL%
)

echo [2/4] Building native acceleration libraries (.dll and .so compatibility)...
call "%SCRIPT_DIR%build_c_extensions.bat"
if %ERRORLEVEL% NEQ 0 (
    echo [WARNING] C++ compilation failed, pure-Python fallbacks will be used.
)

echo [3/4] Running pre-flight verification tests...
call "%SCRIPT_DIR%run_tests.bat"
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Pre-flight tests failed. Aborting deployment.
    exit /b %ERRORLEVEL%
)

echo [4/4] Launching production engine...
call "%SCRIPT_DIR%start_prod.bat" 0.0.0.0 8000
