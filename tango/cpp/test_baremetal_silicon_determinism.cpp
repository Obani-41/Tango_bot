#include "fast_baremetal_silicon_determinism.hpp"
#include <iostream>
#include <cassert>
#include <cmath>

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO BARE-METAL FIRMWARE & SILICON DETERMINISM TEST SUITE  \n";
    std::cout << "============================================================\n";

    // CHECK 1: System Management Interrupt (SMI) Elimination (hwlatdetect / MSR)
    std::cout << "[CHECK 1] Auditing SMI Elimination & Hardware Latency Detector (hwlatdetect)...\n";
    {
        // 1a: Compliant 24-Hour Bare-Metal Run (Zero SMIs, max spike 3.8 us <= 10.0 us)
        const std::string compliant_hwlat =
            "# hwlatdetect 24-hour production run\n"
            "# sample threshold: 10 us, width: 500000 us, window: 1000000 us\n"
            "ts: 1761000000.100000000 inner: 2 us outer: 3.8 us count: 1\n"
            "ts: 1761043200.200000000 inner: 1 us outer: 2.9 us count: 1\n"
            "ts: 1761086400.300000000 inner: 2 us outer: 3.4 us count: 1\n";

        auto rep1 = tango::baremetal::SmiDetector::audit_hwlat_and_msr(compliant_hwlat, 0, 24.0, 10.0);
        assert(rep1.is_hft_compliant == 1);
        assert(rep1.total_smi_count == 0);
        assert(rep1.latency_spikes_detected == 0);
        assert(rep1.max_detected_latency_us <= 10.0);
        std::cout << "  -> Compliant Bare-Metal Run: 24h duration, 0 SMIs, max latency "
                  << rep1.max_detected_latency_us << " µs (<= 10.0 µs threshold).\n";

        // 1b: Non-Compliant Run with BIOS Thermal/ECC SMI Spikes (e.g. 185 us freeze)
        const std::string bad_hwlat =
            "ts: 1761000000.100000000 inner: 2 us outer: 185.4 us count: 1\n"
            "USB Legacy: Enabled\n"
            "Thermal SMI: Enabled\n";

        auto rep2 = tango::baremetal::SmiDetector::audit_hwlat_and_msr(bad_hwlat, 14, 24.0, 10.0);
        assert(rep2.is_hft_compliant == 0);
        assert(rep2.total_smi_count == 14);
        assert(rep2.latency_spikes_detected >= 1);
        assert(rep2.max_detected_latency_us >= 100.0);
        assert(rep2.usb_legacy_disabled == 0);
        assert(rep2.thermal_smi_disabled == 0);
        std::cout << "  -> Hazard detected: 14 SMIs, max freeze "
                  << rep2.max_detected_latency_us << " µs (Correctly flagged for BIOS remediation).\n";
    }

    // CHECK 2: Memory Controller Interleaving & DRAM Bank Rank Pinning (dmidecode)
    std::cout << "[CHECK 2] Auditing DRAM Channel Interleaving & Bank Rank Pinning (dmidecode)...\n";
    {
        // 2a: Compliant 8-Channel Symmetrical DDR5-5600 2Rx4 Configuration (358.4 GB/s)
        const std::string compliant_dmidecode =
            "Handle 0x0010, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_A1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0011, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_B1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0012, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_C1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0013, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_D1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0014, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_E1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0015, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_F1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0016, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_G1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n"
            "Handle 0x0017, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tLocator: CPU0_DIMM_H1\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 2\n"
            "\tType: DDR5\n";

        auto dmi_rep1 = tango::baremetal::DramInterleavingAuditor::audit_dmidecode_memory(compliant_dmidecode, 8);
        assert(dmi_rep1.is_hft_compliant == 1);
        assert(dmi_rep1.channels_populated == 8);
        assert(dmi_rep1.dimm_capacity_uniform == 1);
        assert(dmi_rep1.dimm_speed_uniform == 1);
        assert(dmi_rep1.dimm_rank_uniform == 1);
        assert(std::abs(dmi_rep1.peak_theoretical_bandwidth_gb_s - 358.4) < 0.1);
        assert(dmi_rep1.estimated_asymmetric_penalty_ns == 0.0);
        std::cout << "  -> Compliant DRAM: 8/8 channels symmetrically populated @ 5600 MT/s (Peak BW: "
                  << dmi_rep1.peak_theoretical_bandwidth_gb_s << " GB/s, 0.0 ns asymmetric penalty).\n";

        // 2b: Asymmetric Broken Interleaving (Only 6 channels populated, mixed speeds)
        const std::string broken_dmidecode =
            "Handle 0x0010, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tSpeed: 4800 MT/s\n"
            "\tConfigured Memory Speed: 4800 MT/s\n"
            "\tRank: 2\n"
            "Handle 0x0011, DMI type 17, 92 bytes\n"
            "Memory Device\n"
            "\tSize: 32 GB\n"
            "\tSpeed: 5600 MT/s\n"
            "\tConfigured Memory Speed: 5600 MT/s\n"
            "\tRank: 1\n";

        auto dmi_rep2 = tango::baremetal::DramInterleavingAuditor::audit_dmidecode_memory(broken_dmidecode, 8);
        assert(dmi_rep2.is_hft_compliant == 0);
        assert(dmi_rep2.channels_populated == 2);
        assert(dmi_rep2.dimm_speed_uniform == 0);
        assert(dmi_rep2.dimm_rank_uniform == 0);
        assert(dmi_rep2.estimated_asymmetric_penalty_ns > 40.0);
        std::cout << "  -> Asymmetric DRAM detected: 2/8 channels, mixed speed/rank adds +"
                  << dmi_rep2.estimated_asymmetric_penalty_ns << " ns L3 miss penalty (Correctly flagged).\n";
    }

    // CHECK 3: CPU Microcode & Speculative Execution Barrier Benchmarks
    std::cout << "[CHECK 3] Benchmarking CPU Microcode, Memory Fences & Spin-Wait Pause Intrinsics...\n";
    {
        auto bench = tango::baremetal::CpuMicrocodeBarrierBenchmark::run_benchmark(50000);
        assert(bench.is_hft_compliant == 1);
        std::cout << "  -> rdtsc overhead: " << bench.rdtsc_overhead_cycles << " cycles.\n";
        std::cout << "  -> _mm_pause() latency: " << bench.pause_instruction_cycles << " cycles (prevents pipeline order-violation flushes).\n";
        std::cout << "  -> _mm_lfence() latency: " << bench.lfence_instruction_cycles << " cycles (speculation barrier).\n";
        std::cout << "  -> _mm_mfence() latency: " << bench.mfence_instruction_cycles << " cycles (store buffer drain).\n";
        std::cout << "  -> Core power throttling protection: " << bench.spin_without_pause_watts_est
                  << "W -> " << bench.spin_with_pause_watts_est << "W (Preserves Turbo frequency headroom).\n";
    }

    // CHECK 4: Hardware Watchdog (iTCO_wdt / IPMI BMC & Exchange Cancel-On-Disconnect Dead-Man)
    std::cout << "[CHECK 4] Auditing Hardware Watchdog (iTCO_wdt / IPMI BMC) & Exchange COD...\n";
    {
        tango::baremetal::HardwareWatchdogController wdt(10, 45.0);
        auto s0 = wdt.get_status_report();
        assert(s0.is_armed == 0);

        // Arm watchdog
        wdt.arm();
        auto s1 = wdt.get_status_report();
        assert(s1.is_armed == 1);
        assert(s1.seconds_until_trigger == 10);
        assert(s1.dead_man_switch_swept == 0);

        // Send keepalive ping
        wdt.advance_time_seconds(3);
        assert(wdt.get_status_report().seconds_until_trigger == 7);
        bool ping_ok = wdt.keepalive_ping();
        assert(ping_ok);
        assert(wdt.get_status_report().seconds_until_trigger == 10);
        std::cout << "  -> Watchdog keepalive verified: Heartbeat active, counter reset to 10s.\n";

        // Inject engine freeze / PCIe lock
        std::cout << "  -> Injecting simulated kernel panic / PCIe freeze...\n";
        wdt.inject_engine_freeze();
        auto s2 = wdt.get_status_report();
        assert(s2.seconds_until_trigger == 0);
        assert(s2.dead_man_switch_swept == 1);
        assert(s2.exchange_cod_latency_ms == 45.0);
        std::cout << "  -> Fail-Safe Verified: Hardware Watchdog expired -> BMC Power Cycle initiated, "
                  << "Exchange COD swept resting quotes in " << s2.exchange_cod_latency_ms << " ms.\n";
    }

    std::cout << "============================================================\n";
    std::cout << "ALL BARE-METAL FIRMWARE & SILICON DETERMINISM CHECKS PASSED \n";
    std::cout << "============================================================\n";
    return 0;
}
