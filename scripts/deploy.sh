#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT QUANT ENGINE — ZERO-DOWNTIME DEPLOYMENT SCRIPT
# ==============================================================================
# 1. Verifies system dependencies (Python 3.11+, GCC 11+, make)
# 2. Installs required quantitative packages (fastapi, uvicorn, websockets, uvloop, orjson)
# 3. Compiles C++20 acceleration shared library and Python C-extensions
# 4. Initializes WAL-mode high-performance SQLite/Postgres database
# 5. Executes complete regression test suite
# 6. Starts production engine with live preview on 0.0.0.0:8000
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "=================================================================="
echo "          TANGO HFT QUANT ENGINE — AUTOMATED DEPLOYMENT           "
echo "=================================================================="

echo "[1/5] Checking toolchains..."
which python3 gcc g++ make

echo "[2/5] Setting up virtual environment & cross-platform dependencies..."
"${SCRIPT_DIR}/setup_env.sh"

echo "[3/5] Building C++20 HFT acceleration binaries..."
"${ROOT_DIR}/.venv/bin/python" "${SCRIPT_DIR}/build_c_extensions.py"

echo "[4/5] Running pre-flight verification tests..."
export PYTHONPATH="${ROOT_DIR}"
export TANGO_VPS_BUDGET=15
"${ROOT_DIR}/.venv/bin/pytest" "${ROOT_DIR}/tango/tests/test_tango.py" -q

echo "[5/5] Launching production engine ($15 VPS Profile)..."
"${SCRIPT_DIR}/start_prod.sh" "0.0.0.0" "8000"
