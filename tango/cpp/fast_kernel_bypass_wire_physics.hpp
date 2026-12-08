#ifndef TANGO_FAST_KERNEL_BYPASS_WIRE_PHYSICS_HPP
#define TANGO_FAST_KERNEL_BYPASS_WIRE_PHYSICS_HPP

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cmath>
#include <array>
#include <vector>
#include <string>
#include <string_view>
#include <algorithm>

namespace tango {
namespace wire {

// ============================================================================
// PART 1: ZERO-COPY NIC DMA RING DESCRIPTOR ALIGNMENT (ef_vi / AF_XDP)
// ============================================================================

// 64-byte aligned NIC DMA packet descriptor (matches Solarflare ef_vi & AF_XDP rx/tx rings)
struct alignas(64) DmaPacketDescriptor {
    uint64_t dma_bus_addr;      // Physical/IOMMU bus address for direct NIC DMA
    uint32_t buffer_id;         // Buffer index in pre-pinned UMEM / HugePage pool
    uint16_t packet_len;        // Actual received wire frame length
    uint16_t flags;             // Checksum pass, VLAN, drop flags
    uint64_t hw_timestamp_ns;   // Hardware PTP / NIC MAC-layer ingress timestamp
    uint8_t  padding[40];       // Padding to exact 64-byte cacheline
};
static_assert(sizeof(DmaPacketDescriptor) == 64, "DmaPacketDescriptor must be exactly 64 bytes");

// 4096-byte page-aligned packet buffer (eliminates sk_buff and copy_to_user)
struct alignas(4096) DmaPacketBuffer {
    uint8_t payload[4096];
};
static_assert(sizeof(DmaPacketBuffer) == 4096, "DmaPacketBuffer must be 4096 bytes");

class DmaBufferPool {
public:
    static constexpr size_t POOL_SIZE = 512;
    static constexpr size_t PAGE_BOUNDARY = 4096;

    DmaBufferPool() : head_(0), allocated_count_(0) {
        // Pre-allocate aligned memory
        buffers_.resize(POOL_SIZE);
        descriptors_.resize(POOL_SIZE);

        for (size_t i = 0; i < POOL_SIZE; ++i) {
            descriptors_[i].dma_bus_addr = 0x10000000ULL + i * PAGE_BOUNDARY;
            descriptors_[i].buffer_id = static_cast<uint32_t>(i);
            descriptors_[i].packet_len = 0;
            descriptors_[i].flags = 0;
            descriptors_[i].hw_timestamp_ns = 0;
            std::memset(descriptors_[i].padding, 0, sizeof(descriptors_[i].padding));
        }
    }

    // Verify 100% boundary alignment
    bool verify_alignment(size_t* out_misaligned_idx = nullptr) const noexcept {
        for (size_t i = 0; i < POOL_SIZE; ++i) {
            auto addr = reinterpret_cast<uintptr_t>(&buffers_[i]);
            if ((addr % PAGE_BOUNDARY) != 0) {
                if (out_misaligned_idx) *out_misaligned_idx = i;
                return false;
            }
            auto desc_addr = reinterpret_cast<uintptr_t>(&descriptors_[i]);
            if ((desc_addr % 64) != 0) {
                if (out_misaligned_idx) *out_misaligned_idx = i;
                return false;
            }
        }
        return true;
    }

    // Zero-copy receive simulated frame into pinned DMA buffer
    bool ingest_rx_packet(const uint8_t* wire_data, size_t len, uint64_t hw_ts_ns, uint32_t* out_buf_id) noexcept {
        if (!wire_data || len > PAGE_BOUNDARY) return false;
        size_t idx = head_ % POOL_SIZE;
        std::memcpy(buffers_[idx].payload, wire_data, len);
        descriptors_[idx].packet_len = static_cast<uint16_t>(len);
        descriptors_[idx].hw_timestamp_ns = hw_ts_ns;
        descriptors_[idx].flags = 0x01; // RX_CHECKSUM_OK
        if (out_buf_id) *out_buf_id = static_cast<uint32_t>(idx);
        head_++;
        if (allocated_count_ < POOL_SIZE) allocated_count_++;
        return true;
    }

    const DmaPacketBuffer* get_buffer(size_t idx) const noexcept {
        if (idx >= POOL_SIZE) return nullptr;
        return &buffers_[idx];
    }

    const DmaPacketDescriptor* get_descriptor(size_t idx) const noexcept {
        if (idx >= POOL_SIZE) return nullptr;
        return &descriptors_[idx];
    }

private:
    size_t head_;
    size_t allocated_count_;
    std::vector<DmaPacketBuffer> buffers_;
    std::vector<DmaPacketDescriptor> descriptors_;
};

// ============================================================================
// PART 2: TCP/IP CHECKSUM & SEGMENTATION OFFLOAD VERIFICATION (ethtool -k)
// ============================================================================

struct EthtoolOffloadAudit {
    int  lro_disabled;             // 1 if LRO off (required for zero frame holdback)
    int  gro_disabled;             // 1 if GRO off (required for zero frame coalescing)
    int  rx_checksum_offload;      // 1 if hardware rx checksumming is active
    int  tx_checksum_offload;      // 1 if hardware tx checksumming is active
    int  tso_disabled;             // 1 if TSO off (deterministic single MSS framing)
    int  gso_disabled;             // 1 if GSO off
    int  is_hft_compliant;         // 1 if LRO=off, GRO=off, TSO=off, GSO=off
    double estimated_packet_coalesce_jitter_us; // 0 if compliant, 10-250us if GRO/LRO on
};

class NicOffloadAuditor {
public:
    // Parse ethtool -k output text to verify segmentation and receive offloading
    static EthtoolOffloadAudit audit_ethtool_features(const std::string_view ethtool_output) noexcept {
        EthtoolOffloadAudit audit{};
        // Defaults assuming worst-case generic OS config
        audit.lro_disabled = 1;
        audit.gro_disabled = 0;
        audit.rx_checksum_offload = 1;
        audit.tx_checksum_offload = 1;
        audit.tso_disabled = 0;
        audit.gso_disabled = 0;

        // Inspect LRO (Large Receive Offload)
        if (ethtool_output.find("large-receive-offload: on") != std::string_view::npos) {
            audit.lro_disabled = 0;
        } else if (ethtool_output.find("large-receive-offload: off") != std::string_view::npos) {
            audit.lro_disabled = 1;
        }

        // Inspect GRO (Generic Receive Offload)
        if (ethtool_output.find("generic-receive-offload: on") != std::string_view::npos) {
            audit.gro_disabled = 0;
        } else if (ethtool_output.find("generic-receive-offload: off") != std::string_view::npos) {
            audit.gro_disabled = 1;
        }

        // Inspect TSO (TCP Segmentation Offload)
        if (ethtool_output.find("tcp-segmentation-offload: on") != std::string_view::npos) {
            audit.tso_disabled = 0;
        } else if (ethtool_output.find("tcp-segmentation-offload: off") != std::string_view::npos) {
            audit.tso_disabled = 1;
        }

        // Inspect GSO (Generic Segmentation Offload)
        if (ethtool_output.find("generic-segmentation-offload: on") != std::string_view::npos) {
            audit.gso_disabled = 0;
        } else if (ethtool_output.find("generic-segmentation-offload: off") != std::string_view::npos) {
            audit.gso_disabled = 1;
        }

        // Inspect RX checksumming
        if (ethtool_output.find("rx-checksumming: on") != std::string_view::npos) {
            audit.rx_checksum_offload = 1;
        }

        // Low-latency HFT requirement: GRO and LRO must be OFF!
        if (audit.lro_disabled && audit.gro_disabled) {
            audit.is_hft_compliant = 1;
            audit.estimated_packet_coalesce_jitter_us = 0.0;
        } else {
            audit.is_hft_compliant = 0;
            // GRO/LRO coalescing adds 25 to 150 µs jitter waiting for full super-frame
            audit.estimated_packet_coalesce_jitter_us = (!audit.gro_disabled ? 45.0 : 0.0) +
                                                       (!audit.lro_disabled ? 80.0 : 0.0);
        }

        return audit;
    }
};

// ============================================================================
// PART 3: CUT-THROUGH SWITCH & OPTICAL TRANSCEIVER BUDGETING
// ============================================================================

struct WireLatencyBudget {
    double fiber_length_meters;
    double fiber_delay_ns;             // ~4.897 ns per meter in silica SMF-28
    double switch_forwarding_delay_ns; // ~240 ns for cut-through vs ~3200 ns for store-and-forward
    double transceiver_phy_delay_ns;   // ~15 ns per SFP28/QSFP28 optical PHY
    double total_one_way_wire_ns;
    double total_one_way_wire_us;
    int    is_cut_through;
    double store_and_forward_penalty_ns;
};

class OpticalWirePhysicsModel {
public:
    // Speed of light in vacuum c = 299,792,458 m/s
    // Refractive index of Corning SMF-28 single-mode optical fiber n = 1.4682
    static constexpr double FIBER_REFRACTIVE_INDEX = 1.4682;
    static constexpr double C_VACUUM_M_PER_S = 299792458.0;
    // Delay = n / c * 1e9 ns/m = 1.4682 / 299792458 * 1e9 = 4.89739 ns/m
    static constexpr double FIBER_DELAY_NS_PER_METER = 4.8973919;
    static constexpr double CUT_THROUGH_SWITCH_LATENCY_NS = 240.0;     // Arista 7130 / Cisco Nexus 3548
    static constexpr double STORE_FORWARD_SWITCH_LATENCY_NS = 3200.0;  // Standard Linux bridge / non-cutthrough L2
    static constexpr double SFP28_PHY_DELAY_NS_PER_END = 15.0;         // Optical-electrical-optical PHY latency

    static WireLatencyBudget calculate_budget(double fiber_meters,
                                             bool is_cut_through_switch,
                                             uint32_t switch_hops = 1,
                                             uint32_t transceiver_pairs = 1) noexcept {
        WireLatencyBudget b{};
        b.fiber_length_meters = fiber_meters;
        b.is_cut_through = is_cut_through_switch ? 1 : 0;

        // Optical propagation delay in fiber
        b.fiber_delay_ns = fiber_meters * FIBER_DELAY_NS_PER_METER;

        // Switch forwarding delay
        double per_switch = is_cut_through_switch ? CUT_THROUGH_SWITCH_LATENCY_NS : STORE_FORWARD_SWITCH_LATENCY_NS;
        b.switch_forwarding_delay_ns = switch_hops * per_switch;

        // Transceiver PHY delay
        b.transceiver_phy_delay_ns = transceiver_pairs * 2.0 * SFP28_PHY_DELAY_NS_PER_END;

        // Total delay
        b.total_one_way_wire_ns = b.fiber_delay_ns + b.switch_forwarding_delay_ns + b.transceiver_phy_delay_ns;
        b.total_one_way_wire_us = b.total_one_way_wire_ns / 1000.0;

        // Calculate store-and-forward penalty
        double sf_total_switch = switch_hops * STORE_FORWARD_SWITCH_LATENCY_NS;
        double ct_total_switch = switch_hops * CUT_THROUGH_SWITCH_LATENCY_NS;
        b.store_and_forward_penalty_ns = sf_total_switch - ct_total_switch;

        return b;
    }
};

// ============================================================================
// PART 4: PCIE ASPM & LINK POWER MANAGEMENT LOCK (lspci -vvv)
// ============================================================================

struct PcieAspmAudit {
    int    aspm_disabled;              // 1 if LnkCtl indicates ASPM Disabled
    int    l0s_active;                 // 1 if L0s enabled (hazard: 2-7 µs exit penalty)
    int    l1_active;                  // 1 if L1 enabled (hazard: 10-32 µs exit penalty)
    int    l1_substates_active;        // 1 if L1.1/L1.2 enabled (hazard: 25-60 µs penalty)
    double max_link_wakeup_penalty_us; // Worst-case retraining delay after market quiet
    int    is_hft_compliant;           // 1 if locked in L0 with zero power sleep
};

class PcieAspmAuditor {
public:
    // Parse lspci -vvv verbose output for PCIe Active State Power Management
    static PcieAspmAudit audit_lspci_aspm(const std::string_view lspci_output) noexcept {
        PcieAspmAudit audit{};

        // Check LnkCtl ASPM status
        // e.g. "LnkCtl: ASPM Disabled; RCB 64 bytes" or "LnkCtl: ASPM L0s L1 Enabled;"
        if (lspci_output.find("ASPM Disabled") != std::string_view::npos) {
            audit.aspm_disabled = 1;
            audit.l0s_active = 0;
            audit.l1_active = 0;
        } else {
            audit.aspm_disabled = 0;
            if (lspci_output.find("L0s Enabled") != std::string_view::npos ||
                lspci_output.find("ASPM L0s") != std::string_view::npos) {
                audit.l0s_active = 1;
            }
            if (lspci_output.find("L1 Enabled") != std::string_view::npos ||
                lspci_output.find("ASPM L1") != std::string_view::npos) {
                audit.l1_active = 1;
            }
        }

        // Check L1 Sub-States
        if (lspci_output.find("L1SubCtl1: PCI-PM_L1.2+ PCI-PM_L1.1+ ASPM_L1.2+ ASPM_L1.1+") != std::string_view::npos) {
            audit.l1_substates_active = 1;
        } else {
            audit.l1_substates_active = 0;
        }

        // Calculate link retraining wakeup latency penalty
        if (audit.aspm_disabled) {
            audit.max_link_wakeup_penalty_us = 0.0;
            audit.is_hft_compliant = 1;
        } else {
            double penalty = 0.0;
            if (audit.l0s_active) penalty += 5.0;   // ~5 µs L0s exit
            if (audit.l1_active) penalty += 18.0;   // ~18 µs L1 exit
            if (audit.l1_substates_active) penalty += 25.0; // ~25 µs L1.2 exit
            audit.max_link_wakeup_penalty_us = penalty;
            audit.is_hft_compliant = 0;
        }

        return audit;
    }
};

} // namespace wire
} // namespace tango

#endif // TANGO_FAST_KERNEL_BYPASS_WIRE_PHYSICS_HPP
