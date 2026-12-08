#!/usr/bin/env bash
set -euo pipefail

echo "================================================================================"
echo "AUDIT SUITE: PACKAGE 37 - ADVANCED QUANT ATTRIBUTION & STOCHASTIC STRESS TESTING"
echo "================================================================================"

WORKSPACE_ROOT="/home/user"
CPP_DIR="${WORKSPACE_ROOT}/tango/cpp"

echo "--> [1/6] Running static analysis gate (cppcheck)..."
cppcheck --enable=all --inconclusive --error-exitcode=1 \
    --suppress=unusedFunction --suppress=missingIncludeSystem --suppress=unusedStructMember \
    --suppress=checkersReport --suppress=normalCheckLevelMaxBranches --suppress=unmatchedSuppression \
    "${CPP_DIR}/fast_quant_attribution_stress.hpp" \
    "${CPP_DIR}/test_quant_attribution_stress.cpp"
echo "  [PASS] cppcheck passed with 0 errors."

echo "--> [2/6] Running static analysis gate (clang-tidy)..."
clang-tidy "${CPP_DIR}/test_quant_attribution_stress.cpp" -- -std=c++23 -I"${CPP_DIR}"
echo "  [PASS] clang-tidy passed with 0 errors."

echo "--> [3/6] Compiling Package 37 native test binary (-Wall -Wextra -Werror -std=c++23)..."
g++ -std=c++23 -O3 -march=native -Wall -Wextra -Werror \
    -I"${CPP_DIR}" \
    "${CPP_DIR}/test_quant_attribution_stress.cpp" \
    -o "${CPP_DIR}/test_quant_attribution_stress"
echo "  [PASS] Test binary compiled cleanly."

echo "--> [4/6] Executing native test binary..."
"${CPP_DIR}/test_quant_attribution_stress"
echo "  [PASS] Native test binary executed successfully."

echo "--> [5/6] Building native C-extensions and shared libraries..."
bash "${WORKSPACE_ROOT}/scripts/build_c_extensions.sh"
echo "  [PASS] C-extensions built successfully."

echo "--> [6/6] Executing pytest validation suite..."
pytest "${WORKSPACE_ROOT}/tango/tests/test_quant_attribution_stress.py" -v
echo "  [PASS] Package 37 test suite passed."

echo "================================================================================"
echo "PACKAGE 37 AUDIT COMPLETE: 100% COMPLIANT & VERIFIED"
echo "================================================================================"
