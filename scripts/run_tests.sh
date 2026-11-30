#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT QUANT ENGINE — TEST SUITE RUNNER
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "=================================================================="
echo "          TANGO HFT ENGINE — RUNNING VERIFICATION SUITE           "
echo "=================================================================="

# Compile native extensions first
"${SCRIPT_DIR}/build_c_extensions.sh"

# Automatically bootstrap virtual environment if missing
if [ ! -d "${ROOT_DIR}/.venv" ] && [ ! -d "${ROOT_DIR}/venv" ]; then
    echo "[AUTO-SETUP] Virtual environment not found. Bootstrapping now..."
    "${SCRIPT_DIR}/setup_env.sh"
fi

# Automatically activate virtual environment if present
if [ -f "${ROOT_DIR}/.venv/bin/activate" ]; then
    source "${ROOT_DIR}/.venv/bin/activate"
elif [ -f "${ROOT_DIR}/venv/bin/activate" ]; then
    source "${ROOT_DIR}/venv/bin/activate"
fi

# Ensure all dependencies and .so binaries are verified
python3 "${SCRIPT_DIR}/ensure_dependencies.py"

export PYTHONPATH="${ROOT_DIR}"
pytest "${ROOT_DIR}/tango/tests/test_tango.py" -v --tb=short

echo "=================================================================="
echo "[SUCCESS] All verification gates and unit tests passed cleanly."
echo "=================================================================="
