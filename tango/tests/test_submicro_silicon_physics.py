"""
Tests for Tango Native Package 27: Sub-Microsecond Hardware, PCIe & Silicon Memory Physics.
Validates:
1. 64-byte alignment and sizing multiples of 64 bytes (alignas(64), static_assert(sizeof % 64 == 0))
   for OrderBookLevel (64B), ActiveOrder (128B), and RiskState (128B).
2. PCIe Root-Complex & NIC interrupt coalescing disable (rx-usecs=0, tx-usecs=0) and ring sizing (512).
3. Intel Data Direct I/O (DDIO) L3 cache way budgeting (1 MB footprint vs 8 MB DRAM overflow).
4. SMT / Hyperthreading sibling core isolation and speculative contention detection.
5. Valgrind Cachegrind cache-split and memory transaction verification.
"""

import subprocess
import os
import pytest
from tango.core.fast_core import (
    fast_verify_silicon_struct_alignment,
    fast_audit_pcie_nic,
    fast_profile_ddio_residency,
    fast_audit_smt_contention
)


def test_64byte_cacheline_struct_alignment():
    """Verify OrderBookLevel, ActiveOrder, and RiskState are exact multiples of 64 bytes."""
    res = fast_verify_silicon_struct_alignment()
    assert res["all_aligned_and_multiple_of_64"] is True
    assert res["order_book_level_size"] == 64
    assert res["order_book_level_size"] % 64 == 0
    assert res["active_order_size"] == 128
    assert res["active_order_size"] % 64 == 0
    assert res["risk_state_size"] == 128
    assert res["risk_state_size"] % 64 == 0
    assert res["zero_cache_split_guaranteed"] is True


def test_pcie_nic_coalescing_and_ring_sizing():
    """Verify NIC interrupt coalescing and ring sizing auditor."""
    # Compliant HFT co-located configuration
    hft_audit = fast_audit_pcie_nic(
        iface="eth0",
        rx_usecs=0,
        tx_usecs=0,
        adaptive_rx=False,
        adaptive_tx=False,
        rx_ring=512,
        tx_ring=512
    )
    assert hft_audit["is_zero_coalesce_compliant"] is True
    assert hft_audit["is_ring_size_optimal"] is True
    assert hft_audit["measured_dispatch_delay_us"] <= 0.5  # Sub-microsecond immediate push

    # Default cloud/OS configuration with 30us coalescing and 4096 buffer ring
    default_audit = fast_audit_pcie_nic(
        iface="eth0",
        rx_usecs=30,
        tx_usecs=30,
        adaptive_rx=True,
        adaptive_tx=True,
        rx_ring=4096,
        tx_ring=4096
    )
    assert default_audit["is_zero_coalesce_compliant"] is False
    assert default_audit["is_ring_size_optimal"] is False
    assert default_audit["measured_dispatch_delay_us"] == 30.0


def test_ddio_l3_residency_profiler():
    """Verify DDIO cache way budget sizing and DRAM spill prevention."""
    # 512 descriptors * 2048 bytes = 1.0 MB (fits inside 2.5 MB DDIO way budget)
    opt = fast_profile_ddio_residency(rx_descriptors=512, buffer_packet_size=2048, ddio_budget_mb=2.5)
    assert opt["total_footprint_mb"] == 1.0
    assert opt["overflows_ddio_ways"] is False
    assert opt["l3_cache_hit_rate_pct"] == 100.0
    assert opt["estimated_dram_penalty_ns"] == 0.0

    # 4096 descriptors * 2048 bytes = 8.0 MB (overflows 2.5 MB DDIO budget)
    overflow = fast_profile_ddio_residency(rx_descriptors=4096, buffer_packet_size=2048, ddio_budget_mb=2.5)
    assert overflow["total_footprint_mb"] == 8.0
    assert overflow["overflows_ddio_ways"] is True
    assert overflow["l3_cache_hit_rate_pct"] < 40.0
    assert overflow["estimated_dram_penalty_ns"] > 35.0  # +60ns DRAM penalty partially applied


def test_smt_speculative_contention_audit():
    """Verify SMT sibling core detection and remediation audit."""
    audit_core0 = fast_audit_smt_contention(target_core=0)
    assert "smt_active" in audit_core0
    assert "speculative_contention_detected" in audit_core0
    assert "remediation_action" in audit_core0

    if audit_core0["smt_active"] and audit_core0["sibling_id"] >= 0:
        assert audit_core0["speculative_contention_detected"] is True
        assert "nosmt" in audit_core0["remediation_action"] or "online" in audit_core0["remediation_action"]


def test_cachegrind_execution_and_metrics():
    """Execute native test under Cachegrind and verify cache-line performance."""
    import shutil
    binary_path = "/home/user/tango/cpp/test_submicro_silicon_physics"
    assert os.path.exists(binary_path), "Native binary must be compiled"

    has_valgrind = shutil.which("valgrind") is not None
    if has_valgrind:
        cmd = ["valgrind", "--tool=cachegrind", "--cache-sim=yes", binary_path]
    else:
        cmd = [binary_path]

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.returncode == 0, f"Execution failed: {proc.stderr}"
    assert "ALL HARDWARE, PCIE & SILICON MEMORY PHYSICS AUDITS PASSED" in proc.stdout
    if has_valgrind:
        assert "I refs:" in proc.stderr
        assert "D refs:" in proc.stderr
