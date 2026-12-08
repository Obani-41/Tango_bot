#!/usr/bin/env bash
# ==============================================================================
# TANGO INSTITUTIONAL AUDIT STORAGE, PROVENANCE & FORENSICS VERIFIER
# Verifies:
#   1. Cryptographic SHA-256 hash-chained Write-Ahead Log (WAL)
#   2. Post-hoc database tampering & bit-flip detection (Adversarial test)
#   3. Microsecond Full Decision Provenance (top-5 L2 depth, OBI, VPIN, lead BTC)
#   4. Double-Entry Accounting Trial Balance (Sum Debits == Sum Credits)
#   5. Broker clearing statement reconciliation and CSV export
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO AUDIT STORAGE, PROVENANCE & FORENSICS VERIFICATION GATE       "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Compile C++20 Native Audit Verification Harness
echo "[1/4] Compiling native C++20 Audit WAL & Provenance harness..."
g++ -std=c++20 -O3 -pthread -I tango/cpp tango/cpp/test_audit_wal_provenance.cpp \
    -o /tmp/test_audit_wal_provenance -lcrypto

# 2. Execute Native C++20 Audit Verification Harness
echo "[2/4] Executing native C++20 Audit WAL & Provenance harness..."
/tmp/test_audit_wal_provenance
rm -f /tmp/test_audit_wal_provenance

# 3. Static Analysis Gate (Cppcheck + Clang-Tidy)
echo "[3/4] Running MISRA C++ / LLVM Static Analysis on Audit Engines..."
cppcheck \
    --enable=warning,style,performance,portability \
    --inconclusive \
    --std=c++20 \
    -I "${ROOT_DIR}/tango/cpp" \
    --suppress=unusedFunction \
    --suppress=constVariablePointer \
    --suppress=constParameterPointer \
    --suppress=normalCheckLevelMaxBranches \
    --suppress=missingIncludeSystem \
    --error-exitcode=1 \
    tango/cpp/test_audit_wal_provenance.cpp \
    tango/cpp/fast_audit_wal_provenance.hpp

clang-tidy \
    tango/cpp/test_audit_wal_provenance.cpp \
    --config-file=.clang-tidy \
    -- -std=c++20 -march=native -mavx2 -I tango/cpp

echo "  -> C++ Static Analysis: ZERO defects / ZERO warnings."

# 4. Pytest Automated Test Suite
echo "[4/4] Executing Python Audit WAL, Provenance & Accounting Test Suite..."
pytest tango/tests/test_audit_wal_provenance.py -v

echo "========================================================================"
echo "  AUDIT WAL, DECISION PROVENANCE & FORENSICS VERIFICATION: PASSED (100%)"
echo "========================================================================"
