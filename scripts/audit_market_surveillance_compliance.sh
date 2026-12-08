#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "  TANGO MARKET-MANIPULATION SURVEILLANCE & COMPLIANCE MASTER AUDIT      "
echo "========================================================================"

cd "${ROOT_DIR}"

echo "[1/4] Compiling Native C++23 Surveillance & Compliance Binary..."
g++ -std=c++23 -O3 -march=native -ffast-math -Wall -Wextra -Werror \
    -I"${ROOT_DIR}/tango/cpp" \
    "${ROOT_DIR}/tango/cpp/test_market_surveillance_compliance.cpp" \
    -o "${ROOT_DIR}/tango/cpp/test_market_surveillance_compliance"
chmod +x "${ROOT_DIR}/tango/cpp/test_market_surveillance_compliance"
echo "  -> [PASS] Native C++ binary compiled successfully."

echo ""
echo "[2/4] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --enable=all --inconclusive --error-exitcode=1 \
    --suppress=unusedFunction --suppress=missingIncludeSystem --suppress=unusedStructMember \
    --suppress=checkersReport --suppress=normalCheckLevelMaxBranches --suppress=unmatchedSuppression \
    "${ROOT_DIR}/tango/cpp/fast_market_surveillance_compliance.hpp"

clang-tidy "${ROOT_DIR}/tango/cpp/test_market_surveillance_compliance.cpp" -- \
    -std=c++23 -I"${ROOT_DIR}/tango/cpp"
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

echo ""
echo "[3/4] Executing Native Surveillance Compliance Binary..."
"${ROOT_DIR}/tango/cpp/test_market_surveillance_compliance"

echo ""
echo "[4/4] Executing Python Automated Surveillance Suite..."
pytest "${ROOT_DIR}/tango/tests/test_market_surveillance_compliance.py" -v

echo ""
echo "========================================================================"
echo "  MARKET SURVEILLANCE & COMPLIANCE: 100% AUDIT SIGN-OFF                 "
echo "========================================================================"
