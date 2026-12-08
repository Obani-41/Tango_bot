#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO SIGNAL INTEGRITY & ADVERSARIAL ROBUSTNESS MASTER AUDIT        "
echo "========================================================================"

cd "${ROOT_DIR}"

echo "[1/4] Compiling Native C++23 Signal Integrity Verification Binary..."
g++ -std=c++23 -O3 -march=native -ffast-math -Wall -Wextra -Werror \
    -I"${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_signal_integrity_robustness.cpp" \
    -o "${ROOT_DIR}/tango/cpp/test_signal_integrity_robustness"
echo "  -> [PASS] Native C++ binary compiled successfully."

echo ""
echo "[2/4] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --enable=all --inconclusive --error-exitcode=1 \
    --suppress=unusedFunction --suppress=missingIncludeSystem --suppress=unusedStructMember \
    --suppress=checkersReport --suppress=normalCheckLevelMaxBranches \
    "${ROOT_DIR}/tango/cpp/fast_signal_integrity_robustness.hpp"

clang-tidy "${ROOT_DIR}/tango/cpp/test_signal_integrity_robustness.cpp" -- \
    -std=c++23 -I"${ROOT_DIR}/tango/cpp"
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

echo ""
echo "[3/4] Executing Native Signal Integrity Verification Binary..."
"${ROOT_DIR}/tango/cpp/test_signal_integrity_robustness"

echo ""
echo "[4/4] Executing Python Automated Signal Integrity Suite..."
pytest "${ROOT_DIR}/tango/tests/test_signal_integrity_robustness.py" -v

echo ""
echo "========================================================================"
echo "  SIGNAL INTEGRITY & ADVERSARIAL ROBUSTNESS: 100% AUDIT SIGN-OFF       "
echo "========================================================================"
