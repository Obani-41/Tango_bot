#ifndef TANGO_FAST_SHM_MARKET_SNAPSHOT_HPP
#define TANGO_FAST_SHM_MARKET_SNAPSHOT_HPP

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <atomic>

#pragma pack(push, 8)
/**
 * FastMarketSnapshot
 * Cache-conscious, 8-byte aligned shared memory snapshot structure.
 * Total size: 88 bytes.
 */
struct alignas(8) FastMarketSnapshot {
    uint64_t sequence_id;      // Offset 0 (8 bytes)
    uint64_t timestamp_ns;     // Offset 8 (8 bytes)
    double   best_bid_price;   // Offset 16 (8 bytes)
    double   best_bid_qty;     // Offset 24 (8 bytes)
    double   best_ask_price;   // Offset 32 (8 bytes)
    double   best_ask_qty;     // Offset 40 (8 bytes)
    double   micro_price;      // Offset 48 (8 bytes)
    double   imbalance;        // Offset 56 (8 bytes)
    char     symbol[16];       // Offset 64 (16 bytes)
    uint32_t flags;            // Offset 80 (4 bytes)
    uint32_t reserved;         // Offset 84 (4 bytes - explicit alignment padding)
};
#pragma pack(pop)

// ABI Verification via static_assert
static_assert(sizeof(FastMarketSnapshot) == 88, "FastMarketSnapshot size must be exactly 88 bytes");
static_assert(alignof(FastMarketSnapshot) == 8, "FastMarketSnapshot must be 8-byte aligned");
static_assert(offsetof(FastMarketSnapshot, sequence_id) == 0, "offset sequence_id mismatch");
static_assert(offsetof(FastMarketSnapshot, timestamp_ns) == 8, "offset timestamp_ns mismatch");
static_assert(offsetof(FastMarketSnapshot, best_bid_price) == 16, "offset best_bid_price mismatch");
static_assert(offsetof(FastMarketSnapshot, best_bid_qty) == 24, "offset best_bid_qty mismatch");
static_assert(offsetof(FastMarketSnapshot, best_ask_price) == 32, "offset best_ask_price mismatch");
static_assert(offsetof(FastMarketSnapshot, best_ask_qty) == 40, "offset best_ask_qty mismatch");
static_assert(offsetof(FastMarketSnapshot, micro_price) == 48, "offset micro_price mismatch");
static_assert(offsetof(FastMarketSnapshot, imbalance) == 56, "offset imbalance mismatch");
static_assert(offsetof(FastMarketSnapshot, symbol) == 64, "offset symbol mismatch");
static_assert(offsetof(FastMarketSnapshot, flags) == 80, "offset flags mismatch");
static_assert(offsetof(FastMarketSnapshot, reserved) == 84, "offset reserved mismatch");

/**
 * FastSeqlockSnapshot
 * Atomic Generation-Counter Seqlock for lock-free reader-writer shared memory.
 * Writer: increments sequence to odd before writing, even after writing.
 * Reader: checks sequence before & after; if odd or changed, retries.
 */
struct alignas(64) FastSeqlockSnapshot {
    std::atomic<uint64_t> sequence{0};
    FastMarketSnapshot    data{};

    void write(const FastMarketSnapshot& snap) noexcept {
        uint64_t seq = sequence.load(std::memory_order_relaxed);
        // Step 1: Mark sequence as ODD (writer active)
        sequence.store(seq + 1, std::memory_order_release);
        std::atomic_thread_fence(std::memory_order_release);

        // Step 2: Copy payload
        std::memcpy(&data, &snap, sizeof(FastMarketSnapshot));

        // Step 3: Mark sequence as EVEN (writer done)
        std::atomic_thread_fence(std::memory_order_release);
        sequence.store(seq + 2, std::memory_order_release);
    }

    bool read(FastMarketSnapshot* out_snap, int max_retries = 10) const noexcept {
        if (!out_snap) return false;

        for (int retry = 0; retry < max_retries; ++retry) {
            uint64_t seq1 = sequence.load(std::memory_order_acquire);
            if (seq1 & 1) {
                // Writer currently modifying snapshot; spin/retry
                continue;
            }
            std::atomic_thread_fence(std::memory_order_acquire);

            std::memcpy(out_snap, &data, sizeof(FastMarketSnapshot));

            std::atomic_thread_fence(std::memory_order_acquire);
            uint64_t seq2 = sequence.load(std::memory_order_acquire);

            if (seq1 == seq2) {
                return true; // Clean, non-torn atomic read!
            }
        }
        return false; // Torn read detected after max retries
    }
};

#endif // TANGO_FAST_SHM_MARKET_SNAPSHOT_HPP
