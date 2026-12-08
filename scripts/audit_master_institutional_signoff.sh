#!/usr/bin/env bash
set -euo pipefail

echo "================================================================================"
echo "AUDIT SUITE: SECTION 7 - MASTER INSTITUTIONAL SIGN-OFF CHECKLIST (7-LAYERS)"
echo "================================================================================"

WORKSPACE_ROOT="/home/user"
CPP_DIR="${WORKSPACE_ROOT}/tango/cpp"

echo "--> [1/6] Running static analysis gate (cppcheck)..."
cppcheck --enable=all --inconclusive --error-exitcode=1 \
    --suppress=unusedFunction --suppress=missingIncludeSystem --suppress=unusedStructMember \
    --suppress=checkersReport --suppress=normalCheckLevelMaxBranches --suppress=unmatchedSuppression \
    "${CPP_DIR}/fast_master_institutional_signoff.hpp" \
    "${CPP_DIR}/test_master_institutional_signoff.cpp"
echo "  [PASS] cppcheck passed with 0 errors."

echo "--> [2/6] Running static analysis gate (clang-tidy)..."
clang-tidy "${CPP_DIR}/test_master_institutional_signoff.cpp" -- -std=c++23 -I"${CPP_DIR}"
echo "  [PASS] clang-tidy passed with 0 errors."

echo "--> [3/6] Compiling Section 7 native test binary (-Wall -Wextra -Werror -std=c++23)..."
g++ -std=c++23 -O3 -march=native -Wall -Wextra -Werror \
    -I"${CPP_DIR}" \
    "${CPP_DIR}/test_master_institutional_signoff.cpp" \
    -o "${CPP_DIR}/test_master_institutional_signoff"
echo "  [PASS] Test binary compiled cleanly."

echo "--> [4/6] Executing native test binary..."
"${CPP_DIR}/test_master_institutional_signoff"
echo "  [PASS] Native test binary executed successfully."

echo "--> [5/6] Building native C-extensions and shared libraries..."
bash "${WORKSPACE_ROOT}/scripts/build_c_extensions.sh"
echo "  [PASS] C-extensions built successfully."

echo "--> [6/6] Executing pytest validation suite..."
pytest "${WORKSPACE_ROOT}/tango/tests/test_master_institutional_signoff.py" -v
echo "  [PASS] Section 7 test suite passed."

echo "================================================================================"
echo "MASTER INSTITUTIONAL SIGN-OFF AUDIT COMPLETE: 100% COMPLIANT & CERTIFIED"
echo "================================================================================"
