#!/usr/bin/env bash
# ==============================================================================
# TANGO PYTHON 3.13 RUNTIME, C-API & ASYNCIO CONCURRENCY MASTER AUDIT
# End-to-end institutional verification of:
# 1. Deprecated C-API Audit (Py_LIMITED_API / Python 3.13 Removals & PEP 703 Free-Threading)
# 2. asyncio Task Strong-Reference Retention (Managed set GC reaping protection)
# 3. asyncio.CancelledError Cleanup Safety (Resource teardown & lock release)
# 4. NumPy 2.x + Python 3.13 Scalar/Dtype Strictness & Read-Only Memory Views
# 5. Subprocess & Multiprocessing Fork Safety (multiprocessing spawn enforcement)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO PYTHON 3.13 RUNTIME, C-API & ASYNCIO CONCURRENCY AUDIT       "
echo "========================================================================"

cd "${ROOT_DIR}"

# Gate 1: Deprecated Python 3.13 C-API Static Audit
echo "[1/5] Auditing C/C++ Codebase for Removed Python 3.13 C-API Functions..."
REMOVED_APIS="PyEval_InitThreads|_PyUnicode_Ready|PyObject_AsReadBuffer|PyObject_AsWriteBuffer|PyEval_ThreadsInitialized|Py_OptimizeFlag|Py_DebugFlag|PySys_SetArgv"
MATCHES=$(grep -rnE "\b(${REMOVED_APIS})\b" tango/cpp/ tango/core/ 2>/dev/null || true)
if [ -n "${MATCHES}" ]; then
    echo "  -> [FAIL] Detected removed Python 3.13 C-API functions:"
    echo "${MATCHES}"
    exit 1
fi
echo "  -> [PASS] Zero removed Python 3.13 C-API functions found across all glue headers."

# Verify PEP 703 Free-Threading Py_mod_gil slot
grep -q "Py_mod_gil" tango/cpp/fast_hft_module.c
grep -q "Py_MOD_GIL_NOT_USED" tango/cpp/fast_hft_module.c
echo "  -> [PASS] fast_hft_module.c declares Py_mod_gil (Py_MOD_GIL_NOT_USED) for Python 3.13t free-threading."

# Gate 2: Multiprocessing Fork Safety Check
echo ""
echo "[2/5] Auditing Multiprocessing Start Method (Fork vs Spawn Deadlock Protection)..."
python3 -c "
from tango.core.async_lifecycle import enforce_multiprocessing_spawn
import multiprocessing
method = enforce_multiprocessing_spawn()
assert method == 'spawn', f'Expected spawn, got {method}'
print('  -> [PASS] Multiprocessing strictly enforces \'spawn\' mode (eliminates C++ thread fork deadlocks).')
"

# Gate 3: NumPy 2.x Dtype & C-Contiguous Memory View Check
echo ""
echo "[3/5] Auditing NumPy 2.x Dtype Strictness & Read-Only Memory Safety..."
python3 -c "
import numpy as np
from tango.storage.fast_binary_tick_storage import FastBinaryTickStorage
import tempfile, os

with tempfile.TemporaryDirectory() as tmpdir:
    fpath = os.path.join(tmpdir, 'audit_ticks.dat')
    storage = FastBinaryTickStorage(fpath, 'BTCUSDT')
    storage.append_tick(1770000000.0, 60000.0, 60001.0, 60000.5, 2.0, 1.0)
    arr = storage.read_as_numpy_view()
    assert arr.flags.c_contiguous is True
    assert arr.flags.writeable is False
    assert arr['bid_price'].dtype == np.float64
print('  -> [PASS] NumPy 2.x ndarray capsules enforce C-contiguous, strict np.float64, and writeable=False.')
"

# Gate 4: asyncio Task Retention & Done-Callback Discard Validation
echo ""
echo "[4/5] Auditing asyncio Task Strong-Reference Retention & GC Immunity..."
python3 -c "
import asyncio, gc
from tango.core.async_lifecycle import create_managed_task, get_active_managed_tasks

async def run_test():
    async def worker():
        await asyncio.sleep(0.01)
    t = create_managed_task(worker(), name='audit_task')
    assert t in get_active_managed_tasks()
    gc.collect()
    assert t in get_active_managed_tasks()
    await t
    await asyncio.sleep(0.001)
    assert t not in get_active_managed_tasks()

asyncio.run(run_test())
print('  -> [PASS] Managed asyncio tasks survive forced GC passes and self-discard upon completion.')
"

# Gate 5: Automated Pytest Suite Execution
echo ""
echo "[5/5] Executing Python 3.13 & Asyncio Concurrency Pytest Suite..."
pytest tango/tests/test_python_313_asyncio_concurrency.py -v

echo "========================================================================"
echo "  PYTHON 3.13, C-API & ASYNCIO CONCURRENCY: 100% AUDIT SIGN-OFF        "
echo "========================================================================"
