#!/usr/bin/env bash
# ==============================================================================
# TANGO QUANTITATIVE MICROSTRUCTURE & TOXICITY PHYSICS AUDIT
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO QUANTITATIVE MICROSTRUCTURE & TOXICITY PHYSICS AUDIT          "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Compile & Execute Native C++ Microstructure & Toxicity Harness
echo "[1/2] Executing Native C++ Microstructure & Toxicity Harness..."
g++ -std=c++20 -O3 -march=native -pthread \
    -I "${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_microstructure_toxicity.cpp" \
    -o /tmp/test_microstructure_toxicity

/tmp/test_microstructure_toxicity
rm -f /tmp/test_microstructure_toxicity

# 2. Run Pytest Microstructure Suite
echo ""
echo "[2/2] Running Python 3.13 Microstructure & Toxicity Tests..."
pytest "${ROOT_DIR}/tango/tests/test_microstructure_toxicity.py" -v

echo "========================================================================"
echo "    QUANTITATIVE MICROSTRUCTURE & TOXICITY AUDIT PASSED                 "
echo "========================================================================"
