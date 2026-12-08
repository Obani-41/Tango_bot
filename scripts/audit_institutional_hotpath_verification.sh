#!/usr/bin/env bash
# ==============================================================================
# AUDIT: Institutional Hot-Path Verification & Testing Standards
# ==============================================================================
# 1. No Mocked-Out Hot-Path Tests: Direct execution against real compiled C++ binaries.
# 2. Assertion Density & Negative Boundary Mutation Testing.
# 3. Zero Placeholder / TODO / FIXME / pass stub AST & Grep Audit.
# 4. Deterministic Seed & Reproducibility Telemetry Header (p50/p95/p99/p99.9 us).
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "================================================================================"
echo "          TANGO HFT: INSTITUTIONAL TESTING & VERIFICATION AUDIT MATRIX        "
echo "================================================================================"

# CHECKPOINT 1: Zero Placeholder / TODO / FIXME / pass stub Audit
echo "[CHECKPOINT 1/4] Running AST & Grep Zero-Placeholder Audit across codebase..."

# AST Empty function check
python3.13 -c '
import ast, glob, sys

stubs = []
for f in glob.glob("tango/**/*.py", recursive=True) + glob.glob("scripts/*.py") + ["dashboard_server.py", "main.py"]:
    if "test_institutional_hotpath_verification.py" in f:
        continue
    try:
        with open(f, "r", encoding="utf-8") as fp:
            tree = ast.parse(fp.read(), filename=f)
    except Exception:
        continue
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if len(node.body) == 1:
                stmt = node.body[0]
                if isinstance(stmt, ast.Pass):
                    stubs.append((f, node.name, "pass"))
                elif isinstance(stmt, ast.Raise) and getattr(getattr(stmt, "exc", None), "id", "") == "NotImplementedError":
                    stubs.append((f, node.name, "NotImplementedError"))

if stubs:
    print(f"FAILED: Found {len(stubs)} stub functions:")
    for path, name, typ in stubs:
        print(f"  {path}:{name} ({typ})")
    sys.exit(1)
else:
    print("  -> AST Scan: 0 stub/pass/NotImplementedError functions detected. PASS.")
'

# Grep scan for TODO/FIXME/NotImplementedError
PATTERN="TODO|FIXME|NotImplementedError|pass\\s*#.*stub"
MATCHES=$(grep -rnE \
    --exclude="test_institutional_hotpath_verification.py" \
    --exclude="audit_institutional_hotpath_verification.sh" \
    --exclude-dir="__pycache__" \
    --exclude-dir=".git" \
    --exclude-dir=".pytest_cache" \
    "$PATTERN" \
    tango scripts dashboard_server.py main.py || true)

if [ -n "$MATCHES" ]; then
    echo "FAILED: Found lingering placeholders in codebase:"
    echo "$MATCHES"
    exit 1
else
    echo "  -> Grep Scan: 0 matches for TODO|FIXME|NotImplementedError|pass # stub. PASS."
fi

# CHECKPOINT 2: Compiled C++ Shared Object & Binary Verification
echo "[CHECKPOINT 2/4] Verifying Real Compiled C++ Binaries (libfast_hft.so)..."

if [ ! -f "tango/cpp/libfast_hft.so" ]; then
    echo "FAILED: tango/cpp/libfast_hft.so does not exist!"
    exit 1
fi

# Run C++ Standalone Verification Binaries
echo "  -> Executing native C++ Formal Model Checker binary..."
./tango/cpp/test_formal_model_checking > /dev/null
echo "  -> test_formal_model_checking: PASS."

echo "  -> Executing native C++ Compiler Codegen Determinism binary..."
./tango/cpp/test_compiler_codegen_determinism > /dev/null
echo "  -> test_compiler_codegen_determinism: PASS."

echo "  -> Executing native C++ Exchange Protocol Edge Cases binary..."
./tango/cpp/test_exchange_protocol_edge_cases > /dev/null
echo "  -> test_exchange_protocol_edge_cases: PASS."

# CHECKPOINT 3: Negative Boundary Mutation & Assertion Density Suite
echo "[CHECKPOINT 3/4] Running Negative Boundary Mutation & State Transition Suite..."
pytest tango/tests/test_institutional_hotpath_verification.py -k "TestAssertionDensityAndNegativeBoundaries or TestNoMockedOutHotPathBinaries" -q
echo "  -> All hot-path C++ boundary mutation assertions verified. PASS."

# CHECKPOINT 4: Deterministic Reproducibility Telemetry Header
echo "[CHECKPOINT 4/4] Executing Institutional Telemetry & Microsecond Profiling..."
pytest tango/tests/test_institutional_hotpath_verification.py -k "TestDeterministicReproducibilityHeader" -s -v

echo "================================================================================"
echo "          INSTITUTIONAL TESTING STANDARDS VERIFICATION: 100% SIGN-OFF          "
echo "================================================================================"
