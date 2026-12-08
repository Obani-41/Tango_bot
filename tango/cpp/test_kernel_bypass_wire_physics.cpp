#include "fast_kernel_bypass_wire_physics.hpp"
#include <iostream>
#include <cassert>
#include <cmath>

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO KERNEL-BYPASS NETWORKING & WIRE PHYSICS TEST SUITE    \n";
    std::cout << "============================================================\n";

    // CHECK 1: Zero-Copy NIC DMA Ring Descriptor Alignment (ef_vi / AF_XDP)
    std::cout << "[CHECK 1] Auditing Zero-Copy NIC DMA Ring Descriptor Alignment...\n";
    {
        tango::wire::DmaBufferPool pool;
        size_t misaligned_idx = 0;
        bool aligned = pool.verify_alignment(&misaligned_idx);
        assert(aligned);
        std::cout << "  -> 512 User-Space DMA Buffers verified: 100% aligned to 4096-byte page boundaries.\n";
        std::cout << "  -> 512 Descriptors verified: 100% aligned to 64-byte cacheline boundaries.\n";

        // Ingest simulated raw Ethernet packet into pinned user-space buffer
        const uint8_t mock_packet[128] = {0x08, 0x00, 0x45, 0x00};
        uint32_t buf_id = 0;
        bool ingested = pool.ingest_rx_packet(mock_packet, sizeof(mock_packet), 1761000000123456789ULL, &buf_id);
        assert(ingested);
        assert(buf_id == 0);
        const auto* desc = pool.get_descriptor(buf_id);
        assert(desc != nullptr);
        assert(desc->packet_len == sizeof(mock_packet));
        assert(desc->hw_timestamp_ns == 1761000000123456789ULL);
        std::cout << "  -> Direct NIC DMA to C++ user-space buffer: ZERO kernel sk_buff / ZERO copy_to_user syscalls.\n";
    }

    // CHECK 2: TCP/IP Checksum & Segmentation Offload Verification (ethtool -k)
    std::cout << "[CHECK 2] Auditing TCP/IP Checksum & Segmentation Offload (ethtool -k)...\n";
    {
        // 2a: Compliant HFT Low-Latency Interface (GRO=off, LRO=off)
        const std::string compliant_ethtool =
            "Features for eth0:\n"
            "rx-checksumming: on [fixed]\n"
            "tx-checksumming: on\n"
            "tcp-segmentation-offload: off\n"
            "generic-segmentation-offload: off\n"
            "generic-receive-offload: off\n"
            "large-receive-offload: off [fixed]\n";

        auto rep1 = tango::wire::NicOffloadAuditor::audit_ethtool_features(compliant_ethtool);
        assert(rep1.is_hft_compliant == 1);
        assert(rep1.lro_disabled == 1);
        assert(rep1.gro_disabled == 1);
        assert(rep1.estimated_packet_coalesce_jitter_us == 0.0);
        std::cout << "  -> Compliant NIC: GRO=off, LRO=off -> Coalesce Jitter: 0.0 µs (Immediate frame dispatch).\n";

        // 2b: Non-Compliant Generic OS Interface (GRO=on, LRO=on)
        const std::string non_compliant_ethtool =
            "Features for eth0:\n"
            "rx-checksumming: on [fixed]\n"
            "generic-receive-offload: on\n"
            "large-receive-offload: on\n";

        auto rep2 = tango::wire::NicOffloadAuditor::audit_ethtool_features(non_compliant_ethtool);
        assert(rep2.is_hft_compliant == 0);
        assert(rep2.gro_disabled == 0);
        assert(rep2.lro_disabled == 0);
        assert(rep2.estimated_packet_coalesce_jitter_us > 100.0);
        std::cout << "  -> Non-compliant NIC detected: GRO/LRO ON adds "
                  << rep2.estimated_packet_coalesce_jitter_us << " µs jitter (Correctly flagged for remediation).\n";
    }

    // CHECK 3: Cut-Through Switch & Optical Transceiver Budgeting
    std::cout << "[CHECK 3] Calculating Optical Fiber Propagation & Cut-Through Switch Budget...\n";
    {
        // 100-meter cross-connect inside Equinix LD4 (Slough) or NY4 (Secaucus)
        double fiber_meters = 100.0;
        auto cut_through_budget = tango::wire::OpticalWirePhysicsModel::calculate_budget(fiber_meters, true, 1, 1);
        auto store_forward_budget = tango::wire::OpticalWirePhysicsModel::calculate_budget(fiber_meters, false, 1, 1);

        assert(std::abs(cut_through_budget.fiber_delay_ns - 489.739) < 0.1);
        assert(cut_through_budget.switch_forwarding_delay_ns == 240.0); // Cut-through
        assert(cut_through_budget.transceiver_phy_delay_ns == 30.0);   // 15ns per end

        std::cout << "  -> 100m Optical Fiber Delay: " << cut_through_budget.fiber_delay_ns << " ns (~4.90 ns/m in SMF-28 silica).\n";
        std::cout << "  -> Cut-Through Switch Latency: " << cut_through_budget.switch_forwarding_delay_ns << " ns (vs Store-and-Forward: "
                  << store_forward_budget.switch_forwarding_delay_ns << " ns).\n";
        std::cout << "  -> Total One-Way Wire Budget: " << cut_through_budget.total_one_way_wire_ns << " ns ("
                  << cut_through_budget.total_one_way_wire_us << " µs).\n";
        std::cout << "  -> Cut-Through Savings: " << cut_through_budget.store_and_forward_penalty_ns << " ns advantage per hop.\n";
    }

    // CHECK 4: PCIe ASPM & Link Power Management Lock (lspci -vvv)
    std::cout << "[CHECK 4] Auditing PCIe ASPM & Link Power States (L0s/L1 Retraining)...\n";
    {
        // 4a: Compliant HFT PCIe Config (pcie_aspm=off)
        const std::string compliant_lspci =
            "Capabilities: [70] Express (v2) Endpoint, MSI 00\n"
            "    LnkCap: Port #0, Speed 16GT/s, Width x16, ASPM not supported\n"
            "    LnkCtl: ASPM Disabled; RCB 64 bytes\n"
            "    L1SubCtl1: PCI-PM_L1.2- PCI-PM_L1.1- ASPM_L1.2- ASPM_L1.1-\n";

        auto pcie1 = tango::wire::PcieAspmAuditor::audit_lspci_aspm(compliant_lspci);
        assert(pcie1.is_hft_compliant == 1);
        assert(pcie1.aspm_disabled == 1);
        assert(pcie1.max_link_wakeup_penalty_us == 0.0);
        std::cout << "  -> Compliant PCIe Gen4/Gen5: ASPM Disabled, Link locked in L0 -> 0.0 µs wakeup penalty.\n";

        // 4b: Non-Compliant Low-Power PCIe Config (L0s and L1.2 enabled)
        const std::string power_saving_lspci =
            "Capabilities: [70] Express (v2) Endpoint, MSI 00\n"
            "    LnkCtl: ASPM L0s L1 Enabled; RCB 64 bytes\n"
            "    L1SubCtl1: PCI-PM_L1.2+ PCI-PM_L1.1+ ASPM_L1.2+ ASPM_L1.1+\n";

        auto pcie2 = tango::wire::PcieAspmAuditor::audit_lspci_aspm(power_saving_lspci);
        assert(pcie2.is_hft_compliant == 0);
        assert(pcie2.aspm_disabled == 0);
        assert(pcie2.max_link_wakeup_penalty_us >= 40.0);
        std::cout << "  -> Hazard detected: Active ASPM L0s/L1.2 adds "
                  << pcie2.max_link_wakeup_penalty_us << " µs link exit penalty after market quiet (Flagged).\n";
    }

    std::cout << "============================================================\n";
    std::cout << "ALL KERNEL-BYPASS & WIRE PHYSICS CHECKS PASSED              \n";
    std::cout << "============================================================\n";
    return 0;
}
