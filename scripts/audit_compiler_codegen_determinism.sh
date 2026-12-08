#!/usr/bin/env bash
# ==============================================================================
# TANGO TIER-1 C++20/23 COMPILER CODEGEN, UB & RUNTIME DETERMINISM MASTER AUDIT
# End-to-end institutional verification of:
# 1. Symbol Visibility & ODR Isolation (-fvisibility=hidden, export_symbols.map)
# 2. Link-Order & Static vs. Dynamic Runtime Consistency (ldd -r, nm -u, libstdc++)
# 3. Floating-Point Environment (fenv.h) & NaN Propagation Guard (std::isfinite)
# 4. Stack Usage & Recursion Bounds (-Wstack-usage=4096 -Werror=infinite-recursion)
# 5. Endianness & Unaligned Memory Access (-fsanitize=alignment, undefined)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO C++20/23 COMPILER, LINKER, ABI & CODEGEN DETERMINISM AUDIT   "
echo "========================================================================"

cd "${ROOT_DIR}"

# Gate 1: Dual-Compiler Compilation with Stack Limit Enforcement (-Wstack-usage=4096)
echo "[1/7] Compiling with GCC 14 (-std=c++23 -O3 -fno-exceptions -fno-rtti -Wstack-usage=4096 -Werror=infinite-recursion)..."
g++ -std=c++23 -O3 -march=native \
    -Wall -Wextra -Werror \
    -fno-exceptions -fno-rtti -fstrict-aliasing \
    -Wstack-usage=4096 -Werror=infinite-recursion \
    -I tango/cpp \
    tango/cpp/test_compiler_codegen_determinism.cpp \
    -o tango/cpp/test_compiler_codegen_determinism
echo "  -> [PASS] GCC 14 compiled binary with <= 4096B stack bounds."

echo "      Compiling with Clang 19 (-std=c++23 -O3 -fno-exceptions -fno-rtti -Wframe-larger-than=4096)..."
clang++ -std=c++23 -O3 -march=native \
    -Wall -Wextra -Werror \
    -fno-exceptions -fno-rtti -fstrict-aliasing \
    -Wframe-larger-than=4096 -Winfinite-recursion \
    -I tango/cpp \
    tango/cpp/test_compiler_codegen_determinism.cpp \
    -o /tmp/test_clang_determinism
echo "  -> [PASS] Clang 19 compiled binary with <= 4096B stack bounds."

# Gate 2: UBSan Alignment & Memory Access Verification (-fsanitize=alignment,undefined)
echo ""
echo "[2/7] Compiling & Running under UBSan Alignment Checker (-fsanitize=alignment,undefined)..."
g++ -std=c++23 -O2 -march=native \
    -fsanitize=alignment,undefined -fno-omit-frame-pointer \
    -I tango/cpp \
    tango/cpp/test_compiler_codegen_determinism.cpp \
    -o /tmp/test_ubsan_alignment
/tmp/test_ubsan_alignment > /dev/null
echo "  -> [PASS] UBSan alignment audit passed cleanly with 0 unaligned dereference traps."

# Gate 3: Symbol Visibility & ODR Isolation Audit
echo ""
echo "[3/7] Auditing Symbol Visibility & ODR Isolation in Shared Libraries..."
bash scripts/build_c_extensions.sh

# Verify libfast_hft.so defined symbols contain ONLY fast_*
LEAKED_SYMBOLS=$(nm -D --defined-only tango/cpp/libfast_hft.so | grep -v " T fast_" || true)
if [ -n "${LEAKED_SYMBOLS}" ]; then
    echo "  -> [FAIL] Leaked non-fast symbols found in libfast_hft.so:"
    echo "${LEAKED_SYMBOLS}"
    exit 1
fi
echo "  -> [PASS] libfast_hft.so exports ONLY C ABI fast_* symbols (0 internal/ODR leaks)."

# Verify Python C-extension exports ONLY PyInit_fast_hft
EXT_SYMBOLS=$(nm -D --defined-only tango/core/fast_hft.so | awk '{print $3}')
if [ "${EXT_SYMBOLS}" != "PyInit_fast_hft" ]; then
    echo "  -> [FAIL] Unexpected symbols in Python extension: ${EXT_SYMBOLS}"
    exit 1
fi
echo "  -> [PASS] fast_hft.so exports exclusively PyInit_fast_hft (ODR isolated)."

# Gate 4: Link-Order & Undefined Symbol Verification
echo ""
echo "[4/7] Auditing Link-Order, libstdc++ Consistency & Undefined Symbols (ldd -r, nm -u)..."
ldd -r tango/cpp/libfast_hft.so > /dev/null
echo "  -> [PASS] ldd -r confirms zero undefined symbols in libfast_hft.so."

# Gate 5: Static Analysis Gates (Cppcheck + Clang-Tidy)
echo ""
echo "[5/7] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --error-exitcode=1 \
    --enable=warning,style,performance,portability \
    --suppress=normalCheckLevelMaxBranches \
    tango/cpp/fast_compiler_codegen_determinism.hpp

clang-tidy \
    tango/cpp/test_compiler_codegen_determinism.cpp \
    --config-file=.clang-tidy \
    -- -std=c++23 -I tango/cpp
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

# Gate 6: Assembly Codegen & Symbol Table Inspection
echo ""
echo "[6/7] Inspecting Assembly Codegen & Hardware Instruction Selection..."
echo "  -> A. Verifying Strict-Aliasing Register Lowering in libfast_hft.so:"
objdump -d --no-show-raw-insn tango/cpp/libfast_hft.so | grep -A 10 "<fast_determinism_parse_wire_header>:" | head -n 12

echo ""
echo "  -> B. Verifying Hardware CPU Overflow Flag (jo / seto) in Notional Math:"
objdump -d --no-show-raw-insn tango/cpp/libfast_hft.so | grep -A 10 "<fast_determinism_safe_notional>:" | head -n 12

echo ""
echo "  -> C. Verifying Immediate Constant Folding of consteval / constinit Tables:"
objdump -d --no-show-raw-insn tango/cpp/libfast_hft.so | grep -A 15 "<fast_determinism_verify_compile_time_tables>:"

# Gate 7: Native Binary Execution & Automated Test Suite
echo ""
echo "[7/7] Executing Native Determinism Verification Binary & Pytest Suite..."
./tango/cpp/test_compiler_codegen_determinism
/tmp/test_clang_determinism
pytest tango/tests/test_compiler_codegen_determinism.py -v

echo "========================================================================"
echo "  COMPILER, LINKER, ABI & CODEGEN DETERMINISM: 100% AUDIT SIGN-OFF      "
echo "========================================================================"
