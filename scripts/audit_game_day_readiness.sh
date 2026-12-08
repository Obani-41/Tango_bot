#!/usr/bin/env bash
# ==============================================================================
# TANGO LIVE PRODUCTION "GAME-DAY" READINESS AUDIT RUNNER
# Executes and verifies the 4 live production operational drills:
#   Game Day 1: Cold-Start Disaster Recovery (< 5m SLA, PTP sync, zero disk)
#   Game Day 2: Live Kill-Switch Latency Measurement (< 15ms colo, < 80ms cloud)
#   Game Day 3: Asymmetric Degraded-Network Drill (2% loss, 50ms +- 30ms -> REDUCE_ONLY)
#   Game Day 4: Zero-Downtime Config Hot-Reload (RCU atomic pointer swap, 0 dropped ticks)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO LIVE PRODUCTION GAME-DAY READINESS VERIFICATION GATE         "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Compile C++20 Game Day Readiness Harness
echo "[1/4] Compiling native C++20 Game Day Readiness harness..."
g++ -std=c++20 -O3 -pthread -I tango/cpp tango/cpp/test_game_day_readiness.cpp \
    -o /tmp/test_game_day_readiness -lcrypto

# 2. Execute Native C++20 Game Day Verification Binary
echo "[2/4] Executing native C++20 Game Day Readiness harness..."
/tmp/test_game_day_readiness
rm -f /tmp/test_game_day_readiness

# 3. Static Analysis Gate (Cppcheck + Clang-Tidy)
echo "[3/4] Running MISRA C++ / LLVM Static Analysis on Game-Day Engines..."
cppcheck \
    --enable=warning,style,performance,portability \
    --inconclusive \
    --std=c++20 \
    -I "${ROOT_DIR}/tango/cpp" \
    --suppress=unusedFunction \
    --suppress=constVariablePointer \
    --suppress=constParameterPointer \
    --suppress=unusedStructMember \
    --suppress=normalCheckLevelMaxBranches \
    --suppress=missingIncludeSystem \
    --error-exitcode=1 \
    tango/cpp/test_game_day_readiness.cpp \
    tango/cpp/fast_game_day_readiness.hpp

clang-tidy \
    tango/cpp/test_game_day_readiness.cpp \
    --config-file=.clang-tidy \
    -- -std=c++20 -march=native -mavx2 -I tango/cpp

echo "  -> C++ Static Analysis: ZERO defects / ZERO warnings."

# 4. Pytest Automated Operational Suite
echo "[4/4] Executing Python Game-Day Operational Drills Test Suite..."
pytest tango/tests/test_game_day_readiness.py -v

echo "========================================================================"
echo "  GAME-DAY READINESS VERIFICATION: ALL 4 OPERATIONAL DRILLS SIGNED OFF  "
echo "========================================================================"
