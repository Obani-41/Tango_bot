#!/usr/bin/env bash
# ==============================================================================
# TANGO TIER-1 PYTHON 3.13 HYBRID BOUNDARY, GIL & MEMORY FORENSICS MASTER AUDIT
# End-to-end verification of:
# 1. Zero-Copy POSIX Shared Memory Ring Buffer + Linux eventfd signaling in asyncio
# 2. Python 3.13 PEP 659 Specialized Adaptive Interpreter bytecode stabilization
# 3. Heap allocator memory forensics (mimalloc / jemalloc LD_PRELOAD verification)
# 4. Cross-language exception and panic quarantine (multi-strategy failure isolation)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO PYTHON 3.13 HYBRID BOUNDARY, GIL & FORENSICS MASTER AUDIT    "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Native C++ Compilation Gate
echo "[1/5] Compiling Native C++23 Hybrid Boundary Verification Binary..."
g++ -std=c++23 -O3 -march=native \
    -Wall -Wextra -Werror \
    -fno-exceptions -fno-rtti \
    -I tango/cpp \
    tango/cpp/test_python_hybrid_boundary.cpp \
    -o tango/cpp/test_python_hybrid_boundary
echo "  -> [PASS] Native C++ binary compiled successfully."

# 2. Static Analysis Gates (Cppcheck + Clang-Tidy)
echo ""
echo "[2/5] Running Cppcheck & Clang-Tidy Static Analysis Gates..."
cppcheck --error-exitcode=1 \
    --enable=warning,style,performance,portability \
    --suppress=normalCheckLevelMaxBranches \
    tango/cpp/fast_python_hybrid_boundary.hpp

clang-tidy \
    tango/cpp/test_python_hybrid_boundary.cpp \
    --config-file=.clang-tidy \
    -- -std=c++23 -I tango/cpp
echo "  -> [PASS] Static Analysis: ZERO defects / ZERO warnings."

# 3. Native Binary Execution
echo ""
echo "[3/5] Executing Native Hybrid Boundary Verification Binary..."
./tango/cpp/test_python_hybrid_boundary

# 4. PEP 659 Adaptive Bytecode & Memory Forensics Inspection
echo ""
echo "[4/5] Inspecting Python 3.13 Adaptive Bytecode & Allocator Forensics..."
python3 -c "
import dis
from tango.core.fast_core import FastQuoteSlot, compute_monomorphic_signal, fast_audit_memory_forensics

# Warmup monomorphic signal
q = FastQuoteSlot(50000.0, 50001.0)
for _ in range(150):
    compute_monomorphic_signal(q)

opcodes = [instr.opname for instr in dis.get_instructions(compute_monomorphic_signal, adaptive=True)]
print('  -> Stabilized Bytecodes:', [op for op in opcodes if 'FLOAT' in op or 'SLOT' in op])
assert any('SUBTRACT_FLOAT' in op for op in opcodes)
assert any('MULTIPLY_FLOAT' in op for op in opcodes)

# Standard memory forensics
rep = fast_audit_memory_forensics()
print('  -> Default Heap Forensics:', rep['active_allocator'], '| RSS:', rep['rss_mb'], 'MB | Frag Ratio:', rep['fragmentation_ratio'])
"

echo ""
echo "      Testing under mimalloc LD_PRELOAD..."
./scripts/run_with_mimalloc.sh python3 -c "
from tango.core.fast_core import fast_audit_memory_forensics
rep = fast_audit_memory_forensics()
print('  -> Under mimalloc:', rep['active_allocator'], '| RSS:', rep['rss_mb'], 'MB')
assert rep['is_mimalloc_active'] or rep['is_jemalloc_active']
"

# 5. Automated Python Test Suite
echo ""
echo "[5/5] Executing Python Automated Hybrid Boundary & Forensics Suite..."
pytest tango/tests/test_python_hybrid_boundary.py -v

echo "========================================================================"
echo "  PYTHON 3.13 HYBRID BOUNDARY & FORENSICS: 100% AUDIT SIGN-OFF          "
echo "========================================================================"
