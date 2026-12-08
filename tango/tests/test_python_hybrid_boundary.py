"""
Tests for Tango Native Package 29: Python 3.13 Hybrid Boundary, GIL & Memory Forensics.
Validates:
1. Zero-Copy POSIX Shared-Memory Ring Protocol with Linux eventfd signaling in asyncio.
2. Python 3.13 Specialized Adaptive Interpreter (PEP 659) bytecode stabilization.
3. Memory fragmentation and allocator forensics (mimalloc / jemalloc preload detection).
4. Cross-language exception and panic quarantine preventing multi-strategy failure propagation.
"""

import os
import asyncio
import dis
import subprocess
import pytest
from tango.core.fast_core import (
    FastQuoteSlot,
    compute_monomorphic_signal,
    ShmEventFdRing,
    StrategyQuarantineManager,
    fast_audit_memory_forensics
)


def test_zero_copy_shm_ring_and_eventfd_asyncio():
    """Verify zero-copy shared memory ring with Linux eventfd waking Python asyncio selector."""
    async def _run():
        ring = ShmEventFdRing()
        efd = ring.event_fd
        assert efd >= 0, "Valid Linux eventfd must be acquired"

        loop = asyncio.get_running_loop()
        received_signals = []
        wake_event = asyncio.Event()

        def on_eventfd_ready():
            # Read eventfd 8-byte counter to clear kernel notification
            val = os.eventfd_read(efd)
            assert val >= 1
            while ring.available > 0:
                sig = ring.pop()
                if sig:
                    received_signals.append(sig)
            wake_event.set()

        loop.add_reader(efd, on_eventfd_ready)

        try:
            # Push 3 signals from simulated C++ engine
            assert ring.push(1, 1770000001, 10, 1, 95100.0, 0.25, "BTC/USDT")
            assert ring.push(2, 1770000002, 10, -1, 95150.0, 0.50, "BTC/USDT")
            assert ring.push(3, 1770000003, 12, 1, 3500.0, 5.0, "ETH/USDT")

            # Await kernel wakeup in asyncio without sleep polling
            await asyncio.wait_for(wake_event.wait(), timeout=1.0)

            assert len(received_signals) == 3
            assert received_signals[0]["sequence_num"] == 1
            assert received_signals[0]["strategy_id"] == 10
            assert received_signals[0]["price"] == 95100.0
            assert received_signals[2]["symbol"] == "ETH/USDT"
        finally:
            loop.remove_reader(efd)

    asyncio.run(_run())


def test_pep_659_adaptive_bytecode_stabilization():
    """Verify PEP 659 adaptive interpreter specializes into BINARY_OP_*_FLOAT and LOAD_ATTR_SLOT."""
    q = FastQuoteSlot(50000.0, 50001.0)

    # Warmup loop to trigger Tier 1/2 specialization
    for _ in range(150):
        compute_monomorphic_signal(q)

    # Inspect adaptive bytecode instructions
    opcodes = [instr.opname for instr in dis.get_instructions(compute_monomorphic_signal, adaptive=True)]

    # Assert specialized bytecodes are active
    assert any("SUBTRACT_FLOAT" in op for op in opcodes), f"Expected specialized SUBTRACT_FLOAT, got: {opcodes}"
    assert any("MULTIPLY_FLOAT" in op for op in opcodes), f"Expected specialized MULTIPLY_FLOAT, got: {opcodes}"
    assert any("LOAD_ATTR_SLOT" in op for op in opcodes), f"Expected LOAD_ATTR_SLOT, got: {opcodes}"


def test_memory_forensics_and_allocator_detection():
    """Verify memory forensics auditing RSS, VMS, and heap allocator identity."""
    rep = fast_audit_memory_forensics()
    assert rep["rss_bytes"] > 0
    assert rep["vms_bytes"] > 0
    assert rep["fragmentation_ratio"] >= 1.0
    assert isinstance(rep["active_allocator"], str)
    assert len(rep["active_allocator"]) > 0


def test_strategy_quarantine_panic_isolation():
    """Verify rogue Python strategy exceptions are quarantined without affecting sibling strategies."""
    qm = StrategyQuarantineManager()

    # Strategy 1 resting orders
    qm.register_order(strategy_id=1, order_id=101, price=95000.0, qty=1.0)
    qm.register_order(strategy_id=1, order_id=102, price=95050.0, qty=2.0)

    # Strategy 2 resting orders
    qm.register_order(strategy_id=2, order_id=201, price=3500.0, qty=10.0)

    assert qm.is_active(1) is True
    assert qm.is_active(2) is True

    # Strategy 1 panics with unhandled ZeroDivisionError
    cancelled = qm.handle_fault(strategy_id=1, reason="ZeroDivisionError: division by zero in alpha signal")
    assert cancelled == 2, "Both resting orders for Strategy 1 must be cancelled immediately"

    # Strategy 1 is quarantined and blocked from new quotes
    assert qm.is_active(1) is False
    assert qm.get_fault_count(1) == 1
    assert qm.get_canceled_count(1) == 2
    assert qm.register_order(strategy_id=1, order_id=103, price=95100.0, qty=0.5) is False

    # Strategy 2 remains active and unaffected!
    assert qm.is_active(2) is True
    assert qm.get_fault_count(2) == 0
    assert qm.register_order(strategy_id=2, order_id=202, price=3510.0, qty=5.0) is True

    # Operator manual reset of Strategy 1
    assert qm.reset_quarantine(1) is True
    assert qm.is_active(1) is True


def test_native_hybrid_boundary_binary():
    """Execute native test binary and verify all assertions pass."""
    bin_path = "/home/user/tango/cpp/test_python_hybrid_boundary"
    assert os.path.exists(bin_path), "Native binary must exist"
    proc = subprocess.run([bin_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.returncode == 0, f"Native test failed: {proc.stderr}"
    assert "ALL HYBRID BOUNDARY & MEMORY FORENSICS TESTS PASSED" in proc.stdout
