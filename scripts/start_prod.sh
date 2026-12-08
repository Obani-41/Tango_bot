#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT QUANT ENGINE — HIGH-PERFORMANCE PRODUCTION LAUNCHER
# ==============================================================================
# Configures optimal kernel, scheduler, and Python flags for ultra-low latency:
# - uvloop C-event loop
# - PYTHONOPTIMIZE=2 (removes assertion/docstring overhead)
# - Cache-aligned C++20 HFT native extensions
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
HOST="${1:-0.0.0.0}"
PORT="${2:-8000}"

echo "=================================================================="
echo "          TANGO HFT ENGINE — PRODUCTION INITIALIZATION            "
echo "=================================================================="

# Check and build native C++ extensions if not compiled
if [ ! -f "${ROOT_DIR}/tango/cpp/libfast_hft.so" ] || [ ! -f "${ROOT_DIR}/tango/core/fast_hft.so" ]; then
    echo "[BUILD] Native acceleration modules missing. Compiling now..."
    "${SCRIPT_DIR}/build_c_extensions.sh"
fi

export PYTHONPATH="${ROOT_DIR}"
export PYTHONOPTIMIZE=2
export PYTHONDONTWRITEBYTECODE=0
export TANGO_DB_PATH="${ROOT_DIR}/tango/tango_store.db"
export PYTHONUNBUFFERED=1

VPS_BUDGET="${TANGO_VPS_BUDGET:-15}"
export TANGO_VPS_BUDGET="${VPS_BUDGET}"

if [ "${VPS_BUDGET}" -ge 15 ]; then
    echo "[OK] \$15 VPS Production Profile (2+ vCPUs, 2-4GB RAM):"
    echo "     - Full 64MB SQLite Cache + 256MB MMAP enabled"
    echo "     - MALLOC_ARENA_MAX=4 for multi-threaded allocation"
    echo "     - Sub-millisecond tick buffer capacity"
    export MALLOC_ARENA_MAX=4
else
    echo "[OK] \$5 VPS Low-Memory Profile (1 vCPU, 1GB RAM):"
    echo "     - 16MB SQLite Cache + 64MB MMAP"
    echo "     - MALLOC_ARENA_MAX=2"
    export MALLOC_ARENA_MAX=2
fi

echo "[OK] Environment configured: PYTHONPATH=${PYTHONPATH}"
echo "[OK] Python optimization level: PYTHONOPTIMIZE=${PYTHONOPTIMIZE}"

EXEC_PREFIX=""
if command -v taskset &> /dev/null && [ "$(nproc)" -gt 1 ]; then
    echo "[OK] Multi-core detected ($(nproc) vCPUs): Pinning engine to Core 1 via taskset."
    EXEC_PREFIX="taskset -c 1"
fi

# Automatically bootstrap virtual environment and dependencies if missing
if [ ! -d "${ROOT_DIR}/.venv" ] && [ ! -d "${ROOT_DIR}/venv" ]; then
    echo "[AUTO-SETUP] Virtual environment not found. Bootstrapping now..."
    "${SCRIPT_DIR}/setup_env.sh"
fi

# Automatically activate virtual environment if present
PYTHON_BIN="python3"
if [ -f "${ROOT_DIR}/.venv/bin/activate" ]; then
    echo "[OK] Activating virtual environment: ${ROOT_DIR}/.venv"
    source "${ROOT_DIR}/.venv/bin/activate"
    PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
elif [ -f "${ROOT_DIR}/venv/bin/activate" ]; then
    echo "[OK] Activating virtual environment: ${ROOT_DIR}/venv"
    source "${ROOT_DIR}/venv/bin/activate"
    PYTHON_BIN="${ROOT_DIR}/venv/bin/python"
fi

# Ensure all dependencies and native .so/.dll binaries are installed
"${PYTHON_BIN}" "${SCRIPT_DIR}/ensure_dependencies.py"

echo "[OK] Launching Tango on http://${HOST}:${PORT} ..."

exec ${EXEC_PREFIX} "${PYTHON_BIN}" -O "${ROOT_DIR}/tango/main.py" "${PORT}"
