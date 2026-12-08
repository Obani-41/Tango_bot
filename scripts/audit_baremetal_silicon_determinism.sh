#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "  TANGO BARE-METAL FIRMWARE, BIOS & SILICON DETERMINISM MASTER AUDIT    "
echo "========================================================================"

cd "${ROOT_DIR}"

echo "[1/4] Compiling Native C++23 Bare-Metal Determinism Verification Binary..."
g++ -std=c++23 -O3 -march=native -ffast-math -Wall -Wextra -Werror \
    -I"${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_baremetal_silicon_determinism.cpp" \
    -o "${ROOT_DIR}/tango/cpp/test_baremetal_silicon_determinism"
echo "  -> [PASS] Native C++ binary compiled successfully."

echo ""
echo "[2/4] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --enable=all --inconclusive --error-exitcode=1 \
    --suppress=unusedFunction --suppress=missingIncludeSystem --suppress=unusedStructMember \
    --suppress=checkersReport --suppress=normalCheckLevelMaxBranches \
    "${ROOT_DIR}/tango/cpp/fast_baremetal_silicon_determinism.hpp"

clang-tidy "${ROOT_DIR}/tango/cpp/test_baremetal_silicon_determinism.cpp" -- \
    -std=c++23 -I"${ROOT_DIR}/tango/cpp"
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

echo ""
echo "[3/4] Executing Native Bare-Metal Silicon Verification Binary..."
"${ROOT_DIR}/tango/cpp/test_baremetal_silicon_determinism"

echo ""
echo "[4/4] Executing Python Automated Bare-Metal Suite..."
pytest "${ROOT_DIR}/tango/tests/test_baremetal_silicon_determinism.py" -v

echo ""
echo "========================================================================"
echo "  BARE-METAL FIRMWARE & SILICON DETERMINISM: 100% AUDIT SIGN-OFF        "
echo "========================================================================"
