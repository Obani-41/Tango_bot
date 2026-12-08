#include <iostream>
#include <thread>
#include <vector>
#include <atomic>
#include <cassert>
#include <chrono>
#include "fast_formal_verification.hpp"

using namespace tango::formal;

void test_formal_spsc_concurrency() {
    std::cout << "[CHECK] Running Formal SPSC Concurrency & Memory Ordering Harness...\n";
    FormalSpscRingBuffer<uint64_t, 1024> ring;
    constexpr uint64_t TOTAL_ITEMS = 200'000;
    std::atomic<bool> start_flag{false};
    std::atomic<uint64_t> received_count{0};
    std::atomic<bool> order_violation{false};

    // Producer Thread
    std::thread producer([&]() {
        while (!start_flag.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        for (uint64_t i = 1; i <= TOTAL_ITEMS; ++i) {
            while (!ring.push(i)) {
                std::this_thread::yield();
            }
        }
    });

    // Consumer Thread
    std::thread consumer([&]() {
        while (!start_flag.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        uint64_t expected = 1;
        while (expected <= TOTAL_ITEMS) {
            uint64_t val = 0;
            if (ring.pop(val)) {
                if (val != expected) {
                    order_violation.store(true, std::memory_order_release);
                }
                expected++;
                received_count.fetch_add(1, std::memory_order_relaxed);
            } else {
                std::this_thread::yield();
            }
        }
    });

    // Fire synchronized start
    start_flag.store(true, std::memory_order_release);

    producer.join();
    consumer.join();

    assert(!order_violation.load());
    assert(received_count.load() == TOTAL_ITEMS);
    std::cout << "  -> SPSC: 200,000 items processed with ZERO lost wakeups or order violations.\n";
}

struct alignas(64) InvariantQuote {
    double bid;
    double ask;
    uint64_t seq;
};

void test_formal_seqlock_concurrency() {
    std::cout << "[CHECK] Running Formal Seqlock Consistency & Non-Torn Read Harness...\n";
    FormalSeqlock<InvariantQuote> seqlock;
    // Pre-populate with initial valid state
    seqlock.write(InvariantQuote{100.0, 100.50, 0});

    constexpr uint64_t WRITER_CYCLES = 100'000;
    std::atomic<bool> running{true};
    std::atomic<uint64_t> torn_reads{0};
    std::atomic<uint64_t> total_valid_reads{0};

    // Writer thread updates bid and ask maintaining the invariant ask = bid + 0.5
    std::thread writer([&]() {
        for (uint64_t i = 1; i <= WRITER_CYCLES; ++i) {
            InvariantQuote q;
            q.bid = 100.0 + static_cast<double>(i) * 0.01;
            q.ask = q.bid + 0.50; // Invariant: ask is exactly bid + 0.50
            q.seq = i;
            seqlock.write(q);
        }
        running.store(false, std::memory_order_release);
    });

    // Multiple Reader Threads
    constexpr int NUM_READERS = 4;
    std::vector<std::thread> readers;
    readers.reserve(NUM_READERS);

    for (int r = 0; r < NUM_READERS; ++r) {
        readers.emplace_back([&]() {
            InvariantQuote local_q{};
            while (running.load(std::memory_order_acquire)) {
                if (seqlock.read(local_q)) {
                    // Check for torn reads / memory corruption
                    // If local_q is torn, ask != bid + 0.50
                    const double diff = local_q.ask - local_q.bid;
                    if (diff < 0.49999 || diff > 0.50001) {
                        torn_reads.fetch_add(1, std::memory_order_relaxed);
                    }
                    total_valid_reads.fetch_add(1, std::memory_order_relaxed);
                }
            }
        });
    }

    writer.join();
    for (auto& t : readers) {
        t.join();
    }

    assert(torn_reads.load() == 0);
    assert(total_valid_reads.load() > 0);
    std::cout << "  -> Seqlock: " << total_valid_reads.load() 
              << " concurrent snapshots verified with ZERO torn reads.\n";
}

void test_memory_arena_exhaustion() {
    std::cout << "[CHECK] Running Memory Arena Deterministic Exhaustion & Halting Harness...\n";
    // 1. Safe Halt Mode
    ActiveOrderArena halt_arena(ArenaExhaustionPolicy::SAFE_HALT);
    for (size_t i = 0; i < 4096; ++i) {
        auto* rec = halt_arena.allocate();
        assert(rec != nullptr);
        rec->order_id = i;
    }
    assert(halt_arena.is_exhausted());
    assert(halt_arena.allocated_count() == 4096);

    // 4097th allocation must be rejected safely without std::bad_alloc
    auto* overflow_rec = halt_arena.allocate();
    assert(overflow_rec == nullptr);
    assert(halt_arena.rejection_count() == 1);

    // 2. LRU Eviction Mode
    ActiveOrderArena lru_arena(ArenaExhaustionPolicy::BOUNDED_LRU_EVICT);
    for (size_t i = 0; i < 4096; ++i) {
        auto* rec = lru_arena.allocate();
        assert(rec != nullptr);
        rec->order_id = i;
    }
    assert(lru_arena.is_exhausted());
    // 4097th allocation recycles LRU slot
    auto* evict_rec = lru_arena.allocate();
    assert(evict_rec != nullptr);
    assert(lru_arena.eviction_count() == 1);
    std::cout << "  -> Arena: Fixed 4096-slot pool verified: 0 bad_alloc, safe degradation.\n";
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO FORMAL CONCURRENCY & MEMORY MODEL VERIFICATION HARNESS\n";
    std::cout << "============================================================\n";

    test_formal_spsc_concurrency();
    test_formal_seqlock_concurrency();
    test_memory_arena_exhaustion();

    std::cout << "============================================================\n";
    std::cout << "ALL FORMAL MODEL VERIFICATION TESTS PASSED SUCCESSFULLY\n";
    std::cout << "============================================================\n";
    return 0;
}
