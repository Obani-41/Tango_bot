"""
Package 33 Test Suite: Kernel-Bypass Networking, NIC Firmware & Wire-Level Physics.
Verifies:
1. Zero-Copy NIC DMA Ring Descriptor Alignment (4096-byte page boundary, 64-byte descriptor cacheline).
2. TCP/IP Checksum & Segmentation Offload Verification (ethtool -k LRO/GRO disablement for zero frame holdback).
3. Cut-Through Switch & Optical Fiber Propagation Budgeting (~4.90 ns/meter, 240 ns cut-through vs 3200 ns store-and-forward).
4. PCIe ASPM & Link Power Management Lock (elimination of 2-30 µs L0s/L1 link retraining wakeup latency).
5. Native C++23 verification binary execution.
"""

import subprocess
import pytest
from tango.core.fast_core import (
    DmaBufferPoolWrapper,
    fast_audit_nic_offloads,
    fast_calculate_optical_wire_budget,
    fast_audit_pcie_aspm,
)


def test_dma_buffer_pool_alignment_and_rx():
    """Verify user-space packet buffers are 100% 4096-byte page aligned and descriptors are 64-byte cacheline aligned."""
    pool = DmaBufferPoolWrapper()
    assert pool.verify_alignment() is True

    # Ingest mock raw Ethernet frame
    mock_frame = b"\x08\x00\x45\x00" + b"\x00" * 60
    hw_ts = 1761000000123456789
    buf_id = pool.ingest_rx(mock_frame, hw_ts)
    assert buf_id >= 0


def test_ethtool_offload_audit():
    """Verify that GRO and LRO are flagged and audited for packet coalescing jitter."""
    # Compliant HFT NIC
    compliant_output = """
Features for eth0:
rx-checksumming: on [fixed]
tx-checksumming: on
tcp-segmentation-offload: off
generic-segmentation-offload: off
generic-receive-offload: off
large-receive-offload: off [fixed]
    """
    res1 = fast_audit_nic_offloads(compliant_output)
    assert res1["is_hft_compliant"] is True
    assert res1["lro_disabled"] is True
    assert res1["gro_disabled"] is True
    assert res1["estimated_packet_coalesce_jitter_us"] == 0.0

    # Non-compliant generic OS NIC (adds coalescing delay)
    non_compliant_output = """
Features for eth0:
rx-checksumming: on [fixed]
generic-receive-offload: on
large-receive-offload: on
    """
    res2 = fast_audit_nic_offloads(non_compliant_output)
    assert res2["is_hft_compliant"] is False
    assert res2["gro_disabled"] is False
    assert res2["lro_disabled"] is False
    assert res2["estimated_packet_coalesce_jitter_us"] > 100.0


def test_optical_wire_budget_cut_through():
    """Verify nanosecond optical fiber propagation delay (~4.90 ns/m) and cut-through switch advantage."""
    fiber_meters = 100.0
    budget_ct = fast_calculate_optical_wire_budget(fiber_meters, is_cut_through=True, switch_hops=1, transceiver_pairs=1)
    budget_sf = fast_calculate_optical_wire_budget(fiber_meters, is_cut_through=False, switch_hops=1, transceiver_pairs=1)

    # 100m in SMF-28 silica fiber: ~489.7 ns
    assert abs(budget_ct["fiber_delay_ns"] - 489.74) < 0.2
    # Cut-through switch forwarding: 240 ns
    assert budget_ct["switch_delay_ns"] == 240.0
    # SFP28 PHY delay: 30 ns
    assert budget_ct["phy_delay_ns"] == 30.0
    # Total one-way latency < 1.0 µs
    assert budget_ct["total_one_way_wire_us"] < 1.0

    # Store-and-forward switch forwarding: 3200 ns
    assert budget_sf["switch_delay_ns"] == 3200.0
    # Cut-through saves ~2960 ns per switch hop
    assert budget_ct["store_and_forward_penalty_ns"] == 2960.0


def test_pcie_aspm_audit():
    """Verify PCIe ASPM audit detects link retraining hazards (L0s/L1 sleep states)."""
    # Compliant: ASPM Disabled (pcie_aspm=off)
    compliant_lspci = """
Capabilities: [70] Express (v2) Endpoint, MSI 00
    LnkCap: Port #0, Speed 16GT/s, Width x16, ASPM not supported
    LnkCtl: ASPM Disabled; RCB 64 bytes
    L1SubCtl1: PCI-PM_L1.2- PCI-PM_L1.1- ASPM_L1.2- ASPM_L1.1-
    """
    p1 = fast_audit_pcie_aspm(compliant_lspci)
    assert p1["is_hft_compliant"] is True
    assert p1["aspm_disabled"] is True
    assert p1["max_link_wakeup_penalty_us"] == 0.0

    # Non-compliant: ASPM enabled (hazardous wakeup latency after quiet periods)
    power_saving_lspci = """
Capabilities: [70] Express (v2) Endpoint, MSI 00
    LnkCtl: ASPM L0s L1 Enabled; RCB 64 bytes
    L1SubCtl1: PCI-PM_L1.2+ PCI-PM_L1.1+ ASPM_L1.2+ ASPM_L1.1+
    """
    p2 = fast_audit_pcie_aspm(power_saving_lspci)
    assert p2["is_hft_compliant"] is False
    assert p2["aspm_disabled"] is False
    assert p2["max_link_wakeup_penalty_us"] >= 40.0


def test_native_kernel_bypass_binary():
    """Verify execution of the native C++23 test binary."""
    proc = subprocess.run(
        ["./tango/cpp/test_kernel_bypass_wire_physics"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert "ALL KERNEL-BYPASS & WIRE PHYSICS CHECKS PASSED" in proc.stdout
