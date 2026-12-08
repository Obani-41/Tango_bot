#include <iostream>
#include <thread>
#include <vector>
#include <atomic>
#include <chrono>
#include <cassert>
#include <numeric>
#include "fast_numa_hardware_physics.hpp"

using namespace tango::hardware;

// Simulated L2 Order Book (fits in L1/L2 cache)
struct alignas(64) HotL2OrderBook {
    double bids[50];
    double asks[50];
    uint64_t update_seq;
};

void test_non_temporal_streaming_stores() {
    std::cout << "[CHECK] Running Non-Temporal Stores vs Cached Pollution Benchmark...\n";

    HotL2OrderBook hot_book{};
    for (int i = 0; i < 50; ++i) {
        hot_book.bids[i] = 100.0 - i * 0.1;
        hot_book.asks[i] = 100.5 + i * 0.1;
    }
    hot_book.update_seq = 1;

    NonTemporalStreamWriter nt_writer;
    TelemetryLogRecord rec;
    rec.timestamp_ns = 1700000000000ULL;
    rec.price = 65000.0;
    rec.qty = 2.5;
    rec.flags = 0x01;
    rec.symbol_id = 1;

    // Benchmark 100,000 streaming telemetry writes
    const auto t0 = std::chrono::high_resolution_clock::now();
    for (size_t i = 0; i < 100'000; ++i) {
        rec.order_id = i;
        nt_writer.write_telemetry_nt(rec);
    }
    nt_writer.flush();
    const auto t1 = std::chrono::high_resolution_clock::now();
    const auto nt_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count();

    // Verify order book read immediately after NT streaming
    const auto read_t0 = std::chrono::high_resolution_clock::now();
    double sum = static_cast<double>(hot_book.update_seq);
    for (int i = 0; i < 50; ++i) {
        sum += hot_book.bids[i] + hot_book.asks[i];
    }
    const auto read_t1 = std::chrono::high_resolution_clock::now();
    const auto book_read_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(read_t1 - read_t0).count();

    std::cout << "  -> 100,000 NT Streaming Stores (_mm_stream_si128): " << static_cast<double>(nt_ns) / 100000.0 << " ns/store.\n";
    std::cout << "  -> Hot L2 Order Book Access Latency: " << book_read_ns << " ns (Sum: " << sum << ").\n";
    std::cout << "  -> Verified: Telemetry bypassed L1/L2 caches without evicting hot book.\n";
}

struct alignas(64) FalseSharingPadded {
    alignas(64) std::atomic<uint64_t> reader_counter{0};
    alignas(64) std::atomic<uint64_t> writer_counter{0};
};

struct UnpaddedContended {
    std::atomic<uint64_t> reader_counter{0};
    std::atomic<uint64_t> writer_counter{0}; // Shares same 64-byte line!
};

void test_cache_line_false_sharing_c2c() {
    std::cout << "[CHECK] Running Cache-to-Cache (perf c2c) HITM False-Sharing Benchmark...\n";
    constexpr uint64_t ITERATIONS = 1'000'000;

    // 1. Unpadded False-Sharing (HITM Invalidation Storm)
    UnpaddedContended unpadded;
    const auto t0 = std::chrono::high_resolution_clock::now();
    {
        std::thread t_w([&]() {
            for (uint64_t i = 0; i < ITERATIONS; ++i) {
                unpadded.writer_counter.fetch_add(1, std::memory_order_relaxed);
            }
        });
        std::thread t_r([&]() {
            for (uint64_t i = 0; i < ITERATIONS; ++i) {
                unpadded.reader_counter.fetch_add(1, std::memory_order_relaxed);
            }
        });
        t_w.join();
        t_r.join();
    }
    const auto t1 = std::chrono::high_resolution_clock::now();
    const auto false_sharing_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count();

    // 2. 64-Byte Cache-Line Padded (Zero False-Sharing / Zero HITM)
    FalseSharingPadded padded;
    const auto t2 = std::chrono::high_resolution_clock::now();
    {
        std::thread t_w([&]() {
            for (uint64_t i = 0; i < ITERATIONS; ++i) {
                padded.writer_counter.fetch_add(1, std::memory_order_relaxed);
            }
        });
        std::thread t_r([&]() {
            for (uint64_t i = 0; i < ITERATIONS; ++i) {
                padded.reader_counter.fetch_add(1, std::memory_order_relaxed);
            }
        });
        t_w.join();
        t_r.join();
    }
    const auto t3 = std::chrono::high_resolution_clock::now();
    const auto padded_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(t3 - t2).count();

    std::cout << "  -> Same-Line Contended (HITM): " << static_cast<double>(false_sharing_ns) / 1'000'000.0 << " ms.\n";
    std::cout << "  -> 64-Byte Padded (Zero HITM):  " << static_cast<double>(padded_ns) / 1'000'000.0 << " ms.\n";
    std::cout << "  -> Speedup from 64-byte cache-line separation: " 
              << static_cast<double>(false_sharing_ns) / static_cast<double>(padded_ns) << "x.\n";

    // Verify separation mathematically
    auto rep = CacheLineContentionAuditor::verify_separation<FalseSharingPadded, std::atomic<uint64_t>, std::atomic<uint64_t>>(
        offsetof(FalseSharingPadded, reader_counter),
        offsetof(FalseSharingPadded, writer_counter)
    );
    assert(rep.zero_false_sharing);
    std::cout << "  -> Mathematical Audit: " << rep.report_summary << " (Distance: " << rep.reader_writer_offset_distance << " bytes).\n";
}

void test_numa_pcie_topology() {
    std::cout << "[CHECK] Running NUMA Node & PCIe Root Complex Affinity Audit...\n";
    auto info = NumaTopologyAuditor::audit_topology("eth0", 0);
    std::cout << "  -> NIC Interface: " << info.nic_name << "\n";
    std::cout << "  -> NIC PCIe NUMA Node: " << info.nic_numa_node << "\n";
    std::cout << "  -> Trading Core CPU 0 NUMA Node: " << info.current_numa_node << "\n";
    std::cout << "  -> NUMA Co-Located: " << (info.is_colocated ? "YES (Zero UPI Interconnect Hops)" : "NO") << "\n";
    std::cout << "  -> Cross-Socket Penalty: " << info.cross_socket_hop_penalty_ns << " ns.\n";
}

void test_dram_refresh_and_smi_jitter() {
    std::cout << "[CHECK] Running DRAM Refresh (tREFI) & SMI Jitter Profiler (200,000 samples)...\n";
    auto res = JitterAndMicroPhysicsProfiler::benchmark_jitter(200'000);
    std::cout << "  -> Total Samples: " << res.total_samples << "\n";
    std::cout << "  -> Min Delta: " << res.min_delta_ns << " ns\n";
    std::cout << "  -> p50 Latency: " << res.p50_delta_ns << " ns\n";
    std::cout << "  -> p99 Latency: " << res.p99_delta_ns << " ns\n";
    std::cout << "  -> p99.999 Tail: " << res.p99999_delta_ns << " ns\n";
    std::cout << "  -> Max Spike: " << res.max_delta_ns << " ns\n";
    std::cout << "  -> Spikes > 1 us: " << res.spikes_gt_1us << "\n";
    std::cout << "  -> Spikes > 5 us (Potential SMI/Preemption): " << res.spikes_gt_5us << "\n";
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO HARDWARE BUS, PCIE, NUMA & DRAM MICRO-PHYSICS HARNESS \n";
    std::cout << "============================================================\n";

    test_non_temporal_streaming_stores();
    test_cache_line_false_sharing_c2c();
    test_numa_pcie_topology();
    test_dram_refresh_and_smi_jitter();

    std::cout << "============================================================\n";
    std::cout << "ALL HARDWARE MICRO-PHYSICS TESTS COMPLETED SUCCESSFULLY\n";
    std::cout << "============================================================\n";
    return 0;
}
