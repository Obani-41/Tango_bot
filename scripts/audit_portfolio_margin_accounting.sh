#!/usr/bin/env bash
# ==============================================================================
# TANGO MULTI-SYMBOL PORTFOLIO, MARGIN & PNL ACCOUNTING MASTER AUDIT
# End-to-end institutional verification of:
# 1. Cross-Symbol Exposure & Correlation Cap (8 symbols simultaneously)
# 2. Unrealized PnL Mark-Price vs. Last-Price Divergence & False Panic Suppress
# 3. Partial-Fill Fee & Average Entry Price (VWAP) Calculus with 1e-12 precision
# 4. Zero-Position State Reset (Flat Cleanliness) eliminating 1e-16 dust
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO MULTI-SYMBOL PORTFOLIO, MARGIN & PNL ACCOUNTING AUDIT         "
echo "========================================================================"

cd "${ROOT_DIR}"

# Gate 1: Static Analysis Gates (Cppcheck + Clang-Tidy)
echo "[1/5] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --error-exitcode=1 \
    --enable=warning,style,performance,portability \
    --suppress=normalCheckLevelMaxBranches \
    tango/cpp/fast_portfolio_margin_accounting.hpp

clang-tidy \
    tango/cpp/test_portfolio_margin_accounting.cpp \
    --config-file=.clang-tidy \
    -- -std=c++23 -I tango/cpp
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

# Gate 2: C++23 Native Compilation with Stack Bounds (-Wstack-usage=4096)
echo ""
echo "[2/5] Compiling Native Verification Binary with GCC 14 (-Wstack-usage=4096)..."
g++ -std=c++23 -O3 -march=native \
    -Wall -Wextra -Werror \
    -fno-exceptions -fno-rtti \
    -Wstack-usage=4096 -Werror=infinite-recursion \
    -I tango/cpp \
    tango/cpp/test_portfolio_margin_accounting.cpp \
    -o tango/cpp/test_portfolio_margin_accounting
echo "  -> [PASS] Native verification binary compiled cleanly."

# Gate 3: Native Binary Execution
echo ""
echo "[3/5] Executing Native Multi-Symbol Portfolio & Margin Verification Binary..."
./tango/cpp/test_portfolio_margin_accounting

# Gate 4: Shared Library Rebuild & Symbol Check
echo ""
echo "[4/5] Building C-Extensions & Verifying C ABI Export Linkage..."
bash scripts/build_c_extensions.sh

# Verify exported symbols without SIGPIPE from grep -q
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_portfolio_gate_create" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_portfolio_gate_evaluate_order" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_perpetual_mark_risk_evaluate" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_position_vwap_ledger_create" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_position_vwap_ledger_record_fill" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_position_vwap_ledger_get_state" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_position_vwap_ledger_reset_if_flat" > /dev/null
echo "  -> [PASS] All Package 39 C ABI exports confirmed in libfast_hft.so."

# Gate 5: Automated Pytest Suite Execution
echo ""
echo "[5/5] Executing Multi-Symbol Portfolio & PnL Accounting Pytest Suite..."
pytest tango/tests/test_portfolio_margin_accounting.py -v

echo "========================================================================"
echo "  MULTI-SYMBOL PORTFOLIO, MARGIN & PNL: 100% AUDIT SIGN-OFF             "
echo "========================================================================"
