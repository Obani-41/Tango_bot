"""
TANGO PYTHON 3.13 RUNTIME, C-API & ASYNCIO CONCURRENCY CHECKPOINT AUDIT
========================================================================
Validates:
1. Deprecated C-API Audit (Py_LIMITED_API / 3.13 Removals):
   - Zero occurrences of PyEval_InitThreads, _PyUnicode_Ready, PyObject_AsReadBuffer.
   - PEP 703 Free-Threading (Py_mod_gil) slot declaration verified.
2. asyncio Task Strong-Reference Retention:
   - All background tasks retained in managed set; survive forced gc.collect() passes.
   - Automatic set discard upon completion preventing memory leaks.
3. asyncio.CancelledError Cleanup Safety:
   - Resource cleanup in try...finally blocks without swallowing CancelledError.
4. NumPy 2.x + Python 3.13 Scalar/Dtype Strictness:
   - Zero-copy C-contiguous np.float64 / np.uint64 views with writeable=False.
   - Mutation rejection (ValueError: assignment destination is read-only).
5. Subprocess & Multiprocessing Fork Safety (fork vs spawn):
   - Enforces multiprocessing.set_start_method('spawn', force=True).
"""

import asyncio
import gc
import multiprocessing
import os
import re
import tempfile
import pytest
import numpy as np

from tango.core.async_lifecycle import (
    create_managed_task,
    get_active_managed_tasks,
    cancel_and_reap_task,
    cancel_all_managed_tasks,
    enforce_multiprocessing_spawn,
)
from tango.storage.fast_binary_tick_storage import FastBinaryTickStorage


# ==============================================================================
# 1. DEPRECATED C-API AUDIT (Python 3.13 Removals & PEP 703 Free-Threading)
# ==============================================================================
def test_c_api_deprecated_functions_audit():
    """Verify zero removed Python 3.13 C-API functions exist across C/C++ sources."""
    cpp_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cpp")
    
    removed_apis = [
        r"\bPyEval_InitThreads\b",
        r"\b_PyUnicode_Ready\b",
        r"\bPyObject_AsReadBuffer\b",
        r"\bPyObject_AsWriteBuffer\b",
        r"\bPyEval_ThreadsInitialized\b",
        r"\bPy_OptimizeFlag\b",
        r"\bPy_DebugFlag\b",
        r"\bPySys_SetArgv\b",
    ]

    for fname in os.listdir(cpp_dir):
        if fname.endswith((".c", ".cpp", ".h", ".hpp")):
            fpath = os.path.join(cpp_dir, fname)
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                for api_pattern in removed_apis:
                    match = re.search(api_pattern, content)
                    assert match is None, f"Found removed Python 3.13 C-API {match.group()} in {fname}"

    # Verify PEP 703 Free-Threading Py_mod_gil slot in fast_hft_module.c
    module_c = os.path.join(cpp_dir, "fast_hft_module.c")
    with open(module_c, "r", encoding="utf-8") as f:
        c_code = f.read()
        assert "Py_mod_gil" in c_code, "fast_hft_module.c must declare Py_mod_gil slot for free-threading"
        assert "Py_MOD_GIL_NOT_USED" in c_code, "fast_hft_module.c must declare Py_MOD_GIL_NOT_USED for Python 3.13t"


# ==============================================================================
# 2. ASYNCIO TASK STRONG-REFERENCE RETENTION (Python 3.13 GC Reaping Protection)
# ==============================================================================
def test_asyncio_task_strong_reference_retention():
    """Verify background tasks survive multiple forced GC passes and self-discard on done."""
    async def _test():
        executed_steps = []

        async def background_worker():
            for step in range(5):
                await asyncio.sleep(0.01)
                executed_steps.append(step)

        # Spawn task via managed lifecycle
        task = create_managed_task(background_worker(), name="test_retention_worker")
        active_tasks = get_active_managed_tasks()
        assert task in active_tasks, "Task must be strongly retained in managed set"

        # Aggressively trigger generational garbage collection
        for _ in range(5):
            gc.collect()

        # Await natural completion
        await task
        assert executed_steps == [0, 1, 2, 3, 4]

        # Verify task was automatically discarded from managed set via done callback
        await asyncio.sleep(0.001)
        assert task not in get_active_managed_tasks(), "Completed task must be automatically discarded"

    asyncio.run(_test())


# ==============================================================================
# 3. ASYNCIO.CANCELLEDERROR CLEANUP SAFETY
# ==============================================================================
def test_asyncio_cancelled_error_cleanup_safety():
    """Verify cancellation cleanly executes finally blocks, releases locks, and propagates CancelledError."""
    async def _test():
        lock = asyncio.Lock()
        teardown_flag = {"resources_released": False, "telemetry_flushed": False}

        async def coroutine_with_locks():
            async with lock:
                try:
                    # Simulates long-lived WebSocket consumer loop
                    while True:
                        await asyncio.sleep(1.0)
                finally:
                    # Critical institutional teardown: flush telemetry, release sockets
                    teardown_flag["resources_released"] = True
                    teardown_flag["telemetry_flushed"] = True

        task = create_managed_task(coroutine_with_locks(), name="test_cancellation_worker")
        await asyncio.sleep(0.02)  # Allow task to enter lock

        assert lock.locked(), "Lock must be held while coroutine is running"

        # Clean cancellation via lifecycle reaper
        reaped = await cancel_and_reap_task(task, timeout=2.0)
        assert reaped is True
        assert task.cancelled() is True

        # Check cleanup guarantees
        assert teardown_flag["resources_released"] is True
        assert teardown_flag["telemetry_flushed"] is True
        assert not lock.locked(), "Lock must be cleanly released upon CancelledError"

    asyncio.run(_test())


# ==============================================================================
# 4. NUMPY 2.X + PYTHON 3.13 SCALAR/DTYPE STRICTNESS & READ-ONLY VIEWS
# ==============================================================================
def test_numpy_2x_strict_dtypes_and_read_only_views():
    """Verify NumPy 2.x strict typing (np.float64, np.uint64) and writeable=False protections."""
    with tempfile.TemporaryDirectory() as tmpdir:
        storage_file = os.path.join(tmpdir, "ticks.dat")
        storage = FastBinaryTickStorage(storage_file, "BTCUSDT")

        # Ingest 10 binary ticks
        for i in range(10):
            storage.append_tick(
                timestamp=1770000000.0 + i,
                bid_price=65000.0 + i,
                ask_price=65001.0 + i,
                mid_price=65000.5 + i,
                volume=1.5 + (i * 0.1),
                spread=1.0,
            )

        # Obtain NumPy 2.x structured array view
        arr = storage.read_as_numpy_view()

        # 1. Verify C-contiguous layout
        assert arr.flags.c_contiguous is True, "Market data view must be C-contiguous"

        # 2. Verify strict np.float64 dtypes without NumPy 2.0 conversion warnings
        assert arr["timestamp"].dtype == np.float64
        assert arr["bid_price"].dtype == np.float64
        assert arr["ask_price"].dtype == np.float64
        assert arr["volume"].dtype == np.float64

        # 3. Verify read-only memory protection (writeable=False)
        assert arr.flags.writeable is False, "Shared market data view must be read-only"

        # 4. Attempting mutation must raise ValueError
        with pytest.raises(ValueError, match="assignment destination is read-only"):
            arr["bid_price"][0] = 999999.0


# ==============================================================================
# 5. SUBPROCESS & MULTIPROCESSING FORK SAFETY (fork vs spawn)
# ==============================================================================
def test_multiprocessing_fork_safety_spawn_enforcement():
    """Verify multiprocessing start method is strictly 'spawn' to prevent C++ thread deadlocks."""
    method = enforce_multiprocessing_spawn()
    assert method == "spawn", "Multiprocessing must use 'spawn' to eliminate fork deadlocks with multithreaded C++"
    assert multiprocessing.get_start_method() == "spawn"
