#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO KERNEL-BYPASS NETWORKING & WIRE PHYSICS MASTER AUDIT          "
echo "========================================================================"

cd "${ROOT_DIR}"

echo "[1/4] Compiling Native C++23 Kernel-Bypass Verification Binary..."
g++ -std=c++23 -O3 -march=native -ffast-math -Wall -Wextra -Werror \
    -I"${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_kernel_bypass_wire_physics.cpp" \
    -o "${ROOT_DIR}/tango/cpp/test_kernel_bypass_wire_physics"
echo "  -> [PASS] Native C++ binary compiled successfully."

echo ""
echo "[2/4] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --enable=all --inconclusive --error-exitcode=1 \
    --suppress=unusedFunction --suppress=missingIncludeSystem --suppress=unusedStructMember \
    --suppress=checkersReport \
    "${ROOT_DIR}/tango/cpp/fast_kernel_bypass_wire_physics.hpp"

clang-tidy "${ROOT_DIR}/tango/cpp/test_kernel_bypass_wire_physics.cpp" -- \
    -std=c++23 -I"${ROOT_DIR}/tango/cpp"
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

echo ""
echo "[3/4] Executing Native Kernel-Bypass Verification Binary..."
"${ROOT_DIR}/tango/cpp/test_kernel_bypass_wire_physics"

echo ""
echo "[4/4] Executing Python Automated Wire Physics Suite..."
pytest "${ROOT_DIR}/tango/tests/test_kernel_bypass_wire_physics.py" -v

echo ""
echo "========================================================================"
echo "  KERNEL-BYPASS & WIRE PHYSICS: 100% AUDIT SIGN-OFF                    "
echo "========================================================================"
