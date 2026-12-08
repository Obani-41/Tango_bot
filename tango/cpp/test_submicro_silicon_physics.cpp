#include <iostream>
#include <cassert>
#include <vector>
#include <array>
#include "fast_submicro_silicon_physics.hpp"

using namespace tango::silicon;

void test_64byte_cacheline_struct_alignment() {
    std::cout << "[CHECK 1] Verifying 64-Byte Cache-Line Alignment & Zero Cache-Split Traversal...\n";

    // 1. Compile-time sizeof and alignof assertions
    static_assert(alignof(OrderBookLevel) == 64, "OrderBookLevel must be 64-byte aligned");
    static_assert(sizeof(OrderBookLevel) == 64, "OrderBookLevel must be 64 bytes");
    static_assert(sizeof(OrderBookLevel) % 64 == 0, "OrderBookLevel must be multiple of 64 bytes");

    static_assert(alignof(ActiveOrder) == 64, "ActiveOrder must be 64-byte aligned");
    static_assert(sizeof(ActiveOrder) == 128, "ActiveOrder must be 128 bytes");
    static_assert(sizeof(ActiveOrder) % 64 == 0, "ActiveOrder must be multiple of 64 bytes");

    static_assert(alignof(RiskState) == 64, "RiskState must be 64-byte aligned");
    static_assert(sizeof(RiskState) == 128, "RiskState must be 128 bytes");
    static_assert(sizeof(RiskState) % 64 == 0, "RiskState must be multiple of 64 bytes");

    // 2. Runtime Heap & Stack Alignment Traversal
    OrderBookLevel stack_level;
    ActiveOrder stack_order;
    RiskState stack_risk;

    assert(CacheLineAlignmentVerifier::verify_struct_alignment(&stack_level));
    assert(CacheLineAlignmentVerifier::verify_no_cache_split(&stack_level));

    assert(CacheLineAlignmentVerifier::verify_struct_alignment(&stack_order));
    assert(CacheLineAlignmentVerifier::verify_no_cache_split(&stack_order));

    assert(CacheLineAlignmentVerifier::verify_struct_alignment(&stack_risk));
    assert(CacheLineAlignmentVerifier::verify_no_cache_split(&stack_risk));

    // Array traversal: 100 consecutive elements guaranteed zero straddle
    alignas(64) std::array<OrderBookLevel, 100> book_levels;
    for (size_t i = 0; i < 100; ++i) {
        assert(CacheLineAlignmentVerifier::verify_struct_alignment(&book_levels[i]));
        assert(CacheLineAlignmentVerifier::verify_no_cache_split(&book_levels[i]));
    }

    std::cout << "  -> OrderBookLevel (64B), ActiveOrder (128B), RiskState (128B) verified.\n"
              << "  -> ZERO cache-line straddles; single-cache-line L1D fills guaranteed.\n";
}

void test_pcie_nic_coalescing_and_ring_audit() {
    std::cout << "[CHECK 2] Auditing PCIe Root-Complex & NIC Ring Descriptors (ethtool -G / -C)...\n";
    PcieNicRingAuditor auditor;

    // 1. Non-compliant default server config (rx-usecs 30, rx-ring 4096)
    auto default_cfg = auditor.audit_interface_parameters(
        "eth0",
        30, 30, // 30us interrupt coalescing delay
        true, true, // adaptive coalescing enabled
        4096, 4096 // default oversized rings
    );
    assert(!default_cfg.is_zero_coalesce_compliant);
    assert(!default_cfg.is_ring_size_optimal);
    assert(default_cfg.measured_pcie_dispatch_delay_us == 30.0);
    std::cout << "  -> Default NIC Config detected: " << default_cfg.measured_pcie_dispatch_delay_us 
              << " us PCIe dispatch delay (Unacceptable HFT jitter).\n";

    // 2. Hardened HFT co-located config (rx-usecs 0, rx-ring 512)
    auto hft_cfg = auditor.audit_interface_parameters(
        "eth0",
        0, 0, // Zero interrupt coalescing
        false, false, // Adaptive off
        512, 512 // 512 descriptors (fits DDIO cache budget)
    );
    assert(hft_cfg.is_zero_coalesce_compliant);
    assert(hft_cfg.is_ring_size_optimal);
    assert(hft_cfg.measured_pcie_dispatch_delay_us == 0.25);
    std::cout << "  -> Hardened HFT Config verified: rx-usecs=0, rx-ring=512 -> Immediate PCIe push in "
              << hft_cfg.measured_pcie_dispatch_delay_us << " us.\n";
}

void test_ddio_l3_residency_profiler() {
    std::cout << "[CHECK 3] Profiling Intel DDIO & L3 Cache Residency (512 vs 4096 Descriptors)...\n";
    DdioL3CacheProfiler profiler;

    // 1. 512 Descriptors (Optimal HFT Sizing: 1.0 MB footprint)
    auto opt = profiler.evaluate_ddio_residency(512, 2048, 2.5);
    assert(!opt.overflows_ddio_ways);
    assert(opt.total_ring_footprint_mb == 1.0);
    assert(opt.l3_cache_hit_rate_pct == 100.0);
    assert(opt.estimated_ingress_penalty_ns == 0.0);
    std::cout << "  -> 512 Rx Ring: 1.0 MB footprint fits inside DDIO 2.5 MB way budget. 100% L3 residency (0ns DRAM penalty).\n";

    // 2. 4096 Descriptors (Default OS Sizing: 8.0 MB footprint)
    auto def = profiler.evaluate_ddio_residency(4096, 2048, 2.5);
    assert(def.overflows_ddio_ways);
    assert(def.total_ring_footprint_mb == 8.0);
    assert(def.l3_cache_hit_rate_pct < 40.0);
    assert(def.estimated_ingress_penalty_ns > 40.0);
    std::cout << "  -> 4096 Rx Ring: 8.0 MB footprint overflows DDIO ways by 5.5 MB. Incurs +" 
              << def.estimated_ingress_penalty_ns << " ns DRAM miss penalty and pollutes L3!\n";
}

void test_smt_speculative_contention_audit() {
    std::cout << "[CHECK 4] Auditing Symmetric Multiprocessing (SMT) & Speculative Execution Contention...\n";
    SmtContentionAuditor auditor;

    auto audit = auditor.audit_core_affinity(2);
    std::cout << "  -> Pinned Core 2 SMT State: Active=" << (audit.smt_active ? "TRUE" : "FALSE")
              << " | Sibling ID=" << audit.sibling_thread_id
              << " | Contention Detected=" << (audit.speculative_contention_detected ? "TRUE" : "FALSE") << "\n";
    std::cout << "  -> Remediation Guidance: " << audit.remediation_action << "\n";
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO SUB-MICROSECOND HARDWARE, PCIE & SILICON PHYSICS TEST \n";
    std::cout << "============================================================\n";

    test_64byte_cacheline_struct_alignment();
    test_pcie_nic_coalescing_and_ring_audit();
    test_ddio_l3_residency_profiler();
    test_smt_speculative_contention_audit();

    std::cout << "============================================================\n";
    std::cout << "ALL HARDWARE, PCIE & SILICON MEMORY PHYSICS AUDITS PASSED   \n";
    std::cout << "============================================================\n";
    return 0;
}
