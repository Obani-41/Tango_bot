#ifndef TANGO_FAST_IPC_WATCHDOG_HPP
#define TANGO_FAST_IPC_WATCHDOG_HPP

#include <cstdint>
#include <atomic>
#include <cstring>

/**
 * C++ & Python 3.13 IPC Safety & Watchdog Architecture
 * Provides:
 * 1. Hardware/C++ Watchdog Heartbeat Monitoring Python loop (trips if Python freezes > 50ms).
 * 2. Zero-Copy Simple Binary Encoding (SBE) fixed-size binary frame serialization.
 */

// ----------------------------------------------------------------------
// 1. C++ Watchdog Heartbeat Guard
// ----------------------------------------------------------------------
class alignas(64) CppPythonHeartbeatWatchdog {
private:
    std::atomic<uint64_t> heartbeat_counter_{0};
    std::atomic<uint64_t> last_pulse_ns_{0};
    uint64_t freeze_timeout_ns_{50'000'000ULL}; // 50 ms default
    std::atomic<bool> python_frozen_{false};
    std::atomic<uint32_t> cancellation_trips_{0};

public:
    explicit CppPythonHeartbeatWatchdog(uint64_t timeout_ns = 50'000'000ULL) noexcept
        : freeze_timeout_ns_(timeout_ns) {}

    // Called by Python strategy loop every ~10ms
    void pulse(uint64_t now_ns) noexcept {
        heartbeat_counter_.fetch_add(1, std::memory_order_relaxed);
        last_pulse_ns_.store(now_ns, std::memory_order_release);
        if (python_frozen_.load(std::memory_order_relaxed)) {
            python_frozen_.store(false, std::memory_order_release);
        }
    }

    // Called independently by C++ OMS background thread
    bool evaluate_liveness(uint64_t now_ns) noexcept {
        uint64_t last = last_pulse_ns_.load(std::memory_order_acquire);
        if (last == 0) return true; // Not started yet

        if (now_ns > last && (now_ns - last) > freeze_timeout_ns_) {
            if (!python_frozen_.exchange(true, std::memory_order_acq_rel)) {
                // Trip emergency cancel: C++ independently cancels all resting quotes
                cancellation_trips_.fetch_add(1, std::memory_order_relaxed);
            }
            return false; // FROZEN
        }
        return true; // ALIVE
    }

    bool is_frozen() const noexcept {
        return python_frozen_.load(std::memory_order_acquire);
    }

    uint64_t heartbeat_counter() const noexcept {
        return heartbeat_counter_.load(std::memory_order_relaxed);
    }

    uint32_t cancellation_trips() const noexcept {
        return cancellation_trips_.load(std::memory_order_relaxed);
    }

    void reset() noexcept {
        heartbeat_counter_.store(0, std::memory_order_relaxed);
        last_pulse_ns_.store(0, std::memory_order_relaxed);
        python_frozen_.store(false, std::memory_order_relaxed);
        cancellation_trips_.store(0, std::memory_order_relaxed);
    }
};

// ----------------------------------------------------------------------
// 2. Simple Binary Encoding (SBE) Zero-Copy Frame Header & Body
// ----------------------------------------------------------------------
#pragma pack(push, 1)
struct SbeMessageHeader {
    uint16_t block_length;  // Size of message body
    uint16_t template_id;   // Message schema ID (e.g. 101 = OrderIntent, 102 = Tick)
    uint16_t schema_id;     // Protocol schema ID (e.g. 1)
    uint16_t version;       // Schema version
};

struct SbeOrderIntentFrame {
    SbeMessageHeader header; // 8 bytes
    uint64_t trace_id;       // 8 bytes
    uint64_t timestamp_ns;   // 8 bytes
    uint32_t symbol_id;      // 4 bytes
    int32_t  side;           // 4 bytes (+1 Buy, -1 Sell)
    double   price;          // 8 bytes
    double   quantity;       // 8 bytes
    uint32_t flags;          // 4 bytes (e.g., bit 0 = ReduceOnly, bit 1 = PostOnly)
};
#pragma pack(pop)

static_assert(sizeof(SbeMessageHeader) == 8, "SbeMessageHeader must be exactly 8 bytes");
static_assert(sizeof(SbeOrderIntentFrame) == 52, "SbeOrderIntentFrame must be exactly 52 bytes");

class SbeSerializer {
public:
    static int encode_order_intent(
        char* out_buf,
        size_t buf_len,
        uint64_t trace_id,
        uint64_t timestamp_ns,
        uint32_t symbol_id,
        int32_t side,
        double price,
        double quantity,
        uint32_t flags
    ) noexcept {
        if (!out_buf || buf_len < sizeof(SbeOrderIntentFrame)) return 0;

        auto* frame = reinterpret_cast<SbeOrderIntentFrame*>(out_buf);
        frame->header.block_length = sizeof(SbeOrderIntentFrame) - sizeof(SbeMessageHeader);
        frame->header.template_id = 101;
        frame->header.schema_id = 1;
        frame->header.version = 1;

        frame->trace_id = trace_id;
        frame->timestamp_ns = timestamp_ns;
        frame->symbol_id = symbol_id;
        frame->side = side;
        frame->price = price;
        frame->quantity = quantity;
        frame->flags = flags;

        return sizeof(SbeOrderIntentFrame);
    }

    static const SbeOrderIntentFrame* decode_order_intent(const char* in_buf, size_t len) noexcept {
        if (!in_buf || len < sizeof(SbeOrderIntentFrame)) return nullptr;
        const auto* frame = reinterpret_cast<const SbeOrderIntentFrame*>(in_buf);
        if (frame->header.template_id != 101) return nullptr;
        return frame;
    }
};

#endif // TANGO_FAST_IPC_WATCHDOG_HPP
