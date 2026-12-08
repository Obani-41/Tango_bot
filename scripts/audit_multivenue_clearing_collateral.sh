#!/usr/bin/env bash
# ==============================================================================
# TANGO TIER-1 MULTI-VENUE CLEARING, SETTLEMENT & COLLATERAL MASTER AUDIT
# End-to-end verification of:
# 1. Cross-Venue Hedge Leg Atomicity & Emergency Scratch Routine (< 5 ms SLA)
# 2. Dynamic Liquidation Price & Margin Call Buffer (distance > 15%, MMR < 40%)
# 3. Real-Time Funding Rate & Spot Margin Borrow Carry Accrual Engine
# 4. Exchange Balance & Wallet Transfer Guard (drawdown invariant protection)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO MULTI-VENUE CLEARING & COLLATERAL ATOMICITY MASTER AUDIT     "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Native C++ Compilation Gate
echo "[1/4] Compiling Native C++23 Clearing & Collateral Verification Binary..."
g++ -std=c++23 -O3 -march=native \
    -Wall -Wextra -Werror \
    -fno-exceptions -fno-rtti \
    -I tango/cpp \
    tango/cpp/test_multivenue_clearing_collateral.cpp \
    -o tango/cpp/test_multivenue_clearing_collateral
echo "  -> [PASS] Native C++ binary compiled successfully."

# 2. Static Analysis Gates (Cppcheck + Clang-Tidy)
echo ""
echo "[2/4] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --error-exitcode=1 \
    --enable=warning,style,performance,portability \
    --suppress=normalCheckLevelMaxBranches \
    tango/cpp/fast_multivenue_clearing_collateral.hpp

clang-tidy \
    tango/cpp/test_multivenue_clearing_collateral.cpp \
    --config-file=.clang-tidy \
    -- -std=c++23 -I tango/cpp
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

# 3. Native Binary Execution
echo ""
echo "[3/4] Executing Native Clearing & Collateral Atomicity Binary..."
./tango/cpp/test_multivenue_clearing_collateral

# 4. Automated Python Test Suite
echo ""
echo "[4/4] Executing Python Automated Clearing & Collateral Suite..."
pytest tango/tests/test_multivenue_clearing_collateral.py -v

echo "========================================================================"
echo "  MULTI-VENUE CLEARING & COLLATERAL ATOMICITY: 100% AUDIT SIGN-OFF      "
echo "========================================================================"
