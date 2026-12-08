#!/usr/bin/env bash
# ==============================================================================
# TANGO EXCHANGE PROTOCOL, HTTP/2 & WEBSOCKET EDGE-CASE MASTER AUDIT
# End-to-end institutional verification of:
# 1. WebSocket Frame Defragmentation (FIN=0) & permessage-deflate (RFC 7692)
# 2. HTTP/2 GOAWAY & Connection Drain Handling with Idempotent Query Retry
# 3. Rate-Limit Header Parsing on EVERY response (even 200 OK) & 80% Throttling
# 4. Numeric Precision Formatting, Trailing-Zero Stripping & Modular Alignment
# 5. Server-Side Order Rejection Code Classification (3 Deterministic Actions)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO EXCHANGE PROTOCOL, HTTP/2 & WEBSOCKET EDGE-CASE AUDIT        "
echo "========================================================================"

cd "${ROOT_DIR}"

# Gate 1: Static Analysis Gates (Cppcheck + Clang-Tidy)
echo "[1/5] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --error-exitcode=1 \
    --enable=warning,style,performance,portability \
    --suppress=normalCheckLevelMaxBranches \
    tango/cpp/fast_exchange_protocol_edge_cases.hpp

clang-tidy \
    tango/cpp/test_exchange_protocol_edge_cases.cpp \
    --config-file=.clang-tidy \
    -- -std=c++23 -I tango/cpp
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

# Gate 2: C++23 Native Compilation with Stack Bounds (-Wstack-usage=4096)
echo ""
echo "[2/5] Compiling Native Verification Binary with GCC 14 (-Wstack-usage=4096 -lz)..."
g++ -std=c++23 -O3 -march=native \
    -Wall -Wextra -Werror \
    -fno-exceptions -fno-rtti \
    -Wstack-usage=4096 -Werror=infinite-recursion \
    -I tango/cpp \
    tango/cpp/test_exchange_protocol_edge_cases.cpp \
    -lz \
    -o tango/cpp/test_exchange_protocol_edge_cases
echo "  -> [PASS] Native verification binary compiled cleanly."

# Gate 3: Native Binary Execution
echo ""
echo "[3/5] Executing Native Exchange Protocol & Edge-Case Verification Binary..."
./tango/cpp/test_exchange_protocol_edge_cases

# Gate 4: Shared Library Rebuild & Symbol Check
echo ""
echo "[4/5] Building C-Extensions & Verifying C ABI Export Linkage..."
bash scripts/build_c_extensions.sh

# Verify exported symbols without SIGPIPE from grep -q
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_ws_defragment_ingest" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_ws_decompress_deflate" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_http2_process_goaway" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_ratelimit_parse_headers" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_numeric_format_aligned" > /dev/null
nm -D --defined-only tango/cpp/libfast_hft.so | grep "fast_order_reject_classify" > /dev/null
echo "  -> [PASS] All 6 Package 31 C ABI exports confirmed in libfast_hft.so."

# Gate 5: Automated Pytest Suite Execution
echo ""
echo "[5/5] Executing Exchange Protocol Edge-Cases Pytest Suite..."
pytest tango/tests/test_exchange_protocol_edge_cases.py -v

echo "========================================================================"
echo "  EXCHANGE PROTOCOL, HTTP/2 & WS EDGE-CASES: 100% AUDIT SIGN-OFF        "
echo "========================================================================"
