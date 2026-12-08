#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT ENGINE — VIRTUAL ENVIRONMENT SETUP (LINUX / MACOS)
# ==============================================================================
# Creates an isolated .venv to prevent dependency conflicts and compiles
# the C++ native acceleration modules automatically.
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "=========================================================="
echo "  TANGO HFT ENGINE — VIRTUAL ENVIRONMENT SETUP (LINUX/MAC) "
echo "=========================================================="

if [ ! -d "${ROOT_DIR}/.venv" ]; then
    echo "[1/3] Creating virtual environment at .venv ..."
    python3 -m venv "${ROOT_DIR}/.venv"
else
    echo "[1/3] Virtual environment already exists at .venv"
fi

echo "[2/3] Installing dependencies into .venv ..."
"${ROOT_DIR}/.venv/bin/pip" install --upgrade pip
"${ROOT_DIR}/.venv/bin/pip" install -r "${ROOT_DIR}/requirements.txt"

echo "[3/3] Compiling native acceleration modules ..."
"${ROOT_DIR}/.venv/bin/python" "${SCRIPT_DIR}/build_c_extensions.py"

echo "=========================================================="
echo "[SUCCESS] Environment ready! To activate in your terminal:"
echo "    source .venv/bin/activate"
echo "To start the platform:"
echo "    ./scripts/start_prod.sh 0.0.0.0 8000"
echo "=========================================================="
