"""
Package 34 Test Suite: Bare-Metal Firmware, BIOS & Silicon Determinism.
Verifies:
1. System Management Interrupt (SMI) Elimination (hwlatdetect / MSR 0x34).
2. Memory Controller Interleaving & DRAM Bank Rank Pinning (dmidecode Type 17).
3. CPU Microcode & Speculative Execution Barrier Benchmarking (pause / lfence / mfence).
4. Hardware Watchdog (iTCO_wdt / IPMI BMC) & Exchange Cancel-On-Disconnect Dead-Man Sweep.
5. Native C++23 verification binary execution.
"""

import subprocess
import pytest
from tango.core.fast_core import (
    fast_audit_smi_hwlat,
    fast_audit_dram_interleaving,
    fast_benchmark_cpu_barriers,
    HardwareWatchdogWrapper,
)


def test_smi_elimination_audit():
    """Verify 24-hour hwlatdetect and MSR 0x34 SMI elimination audit."""
    # Compliant 24-hour run: zero SMIs, max spike 3.5 µs
    compliant_log = """
    # hwlatdetect 24-hour production run
    ts: 1761000000.100000000 inner: 2 us outer: 3.5 us count: 1
    ts: 1761043200.200000000 inner: 1 us outer: 2.8 us count: 1
    ts: 1761086400.300000000 inner: 2 us outer: 3.2 us count: 1
    """
    res1 = fast_audit_smi_hwlat(compliant_log, msr_smi_delta=0, duration_hours=24.0, latency_threshold_us=10.0)
    assert res1["is_hft_compliant"] is True
    assert res1["total_smi_count"] == 0
    assert res1["latency_spikes_detected"] == 0
    assert res1["max_detected_latency_us"] <= 10.0
    assert "PASS" in res1["diagnostic"]

    # Non-compliant run: 12 SMIs and 150 µs thermal/ECC freeze
    bad_log = """
    ts: 1761000000.100000000 inner: 2 us outer: 154.2 us count: 1
    USB Legacy: Enabled
    Thermal SMI: Enabled
    """
    res2 = fast_audit_smi_hwlat(bad_log, msr_smi_delta=12, duration_hours=24.0, latency_threshold_us=10.0)
    assert res2["is_hft_compliant"] is False
    assert res2["total_smi_count"] == 12
    assert res2["latency_spikes_detected"] >= 1
    assert res2["max_detected_latency_us"] >= 100.0
    assert res2["usb_legacy_disabled"] is False
    assert res2["thermal_smi_disabled"] is False


def test_dram_interleaving_audit():
    """Verify symmetric DRAM channel population (1DPC/2DPC) and detection of asymmetric interleaving penalties."""
    # Compliant 8-channel DDR5-5600 2Rx4 configuration
    compliant_dmidecode = """
    Handle 0x0010, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_A1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0011, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_B1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0012, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_C1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0013, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_D1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0014, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_E1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0015, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_F1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0016, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_G1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    Handle 0x0017, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Locator: CPU0_DIMM_H1
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 2
        Type: DDR5
    """
    rep1 = fast_audit_dram_interleaving(compliant_dmidecode, expected_channels=8)
    assert rep1["is_hft_compliant"] is True
    assert rep1["channels_populated"] == 8
    assert rep1["dimm_capacity_uniform"] is True
    assert rep1["dimm_speed_uniform"] is True
    assert rep1["dimm_rank_uniform"] is True
    assert abs(rep1["peak_theoretical_bandwidth_gb_s"] - 358.4) < 0.2
    assert rep1["estimated_asymmetric_penalty_ns"] == 0.0

    # Asymmetric 2-channel broken interleaving
    broken_dmidecode = """
    Handle 0x0010, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Speed: 4800 MT/s
        Configured Memory Speed: 4800 MT/s
        Rank: 2
    Handle 0x0011, DMI type 17, 92 bytes
    Memory Device
        Size: 32 GB
        Speed: 5600 MT/s
        Configured Memory Speed: 5600 MT/s
        Rank: 1
    """
    rep2 = fast_audit_dram_interleaving(broken_dmidecode, expected_channels=8)
    assert rep2["is_hft_compliant"] is False
    assert rep2["channels_populated"] == 2
    assert rep2["dimm_speed_uniform"] is False
    assert rep2["dimm_rank_uniform"] is False
    assert rep2["estimated_asymmetric_penalty_ns"] >= 45.0


def test_cpu_microcode_barriers_benchmark():
    """Verify hardware cycle measurements for pause, lfence, mfence, and thermal power conservation."""
    bench = fast_benchmark_cpu_barriers(iterations=20000)
    assert bench["is_hft_compliant"] is True
    assert bench["rdtsc_overhead_cycles"] > 0.0
    assert bench["pause_instruction_cycles"] >= 5.0
    assert bench["spin_with_pause_watts_est"] < bench["spin_without_pause_watts_est"]
    # Power reduction preserves Turbo headroom
    assert bench["spin_without_pause_watts_est"] >= 15.0
    assert bench["spin_with_pause_watts_est"] <= 6.0


def test_hardware_watchdog_and_dead_man_switch():
    """Verify Linux /dev/watchdog & IPMI BMC dead-man fail-safe integration."""
    wdt = HardwareWatchdogWrapper(timeout_sec=10, cod_latency_ms=45.0)
    s0 = wdt.get_status()
    assert s0["is_armed"] is False

    wdt.arm()
    s1 = wdt.get_status()
    assert s1["is_armed"] is True
    assert s1["seconds_until_trigger"] == 10
    assert s1["dead_man_switch_swept"] is False

    # Simulate heartbeat ping
    wdt.advance_time(4)
    assert wdt.get_status()["seconds_until_trigger"] == 6
    assert wdt.ping() is True
    assert wdt.get_status()["seconds_until_trigger"] == 10

    # Simulate engine freeze / bus lock
    wdt.freeze()
    s2 = wdt.get_status()
    assert s2["seconds_until_trigger"] == 0
    assert s2["dead_man_switch_swept"] is True
    assert s2["exchange_cod_latency_ms"] == 45.0
    assert "FAIL_SAFE_ACTIVE" in s2["diagnostic"]


def test_native_baremetal_silicon_binary():
    """Verify execution of the native C++23 baremetal silicon determinism binary."""
    proc = subprocess.run(
        ["./tango/cpp/test_baremetal_silicon_determinism"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert "ALL BARE-METAL FIRMWARE & SILICON DETERMINISM CHECKS PASSED" in proc.stdout
