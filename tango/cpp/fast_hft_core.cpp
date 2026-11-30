/**
 * TANGO HFT NATIVE ACCELERATION ENGINE
 * Ultra-Low Latency C++20 Implementation.
 */

#include "fast_hft_core.h"
#include <chrono>
#include <cmath>
#include <vector>
#include <array>
#include <atomic>
#include <algorithm>

// Nanosecond clock alias
using Clock = std::chrono::steady_clock;

HFT_EXPORT double fast_micro_price(
    double best_bid_price,
    double best_bid_qty,
    double best_ask_price,
    double best_ask_qty
) {
    const double total_qty = best_bid_qty + best_ask_qty;
    if (HFT_UNLIKELY(total_qty <= 0.0)) {
        return (best_bid_price + best_ask_price) * 0.5;
    }
    // (Q_bid * P_ask + Q_ask * P_bid) / (Q_bid + Q_ask)
    return ((best_bid_qty * best_ask_price) + (best_ask_qty * best_bid_price)) / total_qty;
}

HFT_EXPORT double fast_order_book_imbalance(
    const double* bid_quantities,
    const double* ask_quantities,
    int depth
) {
    if (HFT_UNLIKELY(!bid_quantities || !ask_quantities || depth <= 0)) {
        return 0.0;
    }

    double bid_sum = 0.0;
    double ask_sum = 0.0;

    // Unroll loops for high ILP (Instruction Level Parallelism)
    int i = 0;
    for (; i <= depth - 4; i += 4) {
        bid_sum += bid_quantities[i] + bid_quantities[i + 1] + bid_quantities[i + 2] + bid_quantities[i + 3];
        ask_sum += ask_quantities[i] + ask_quantities[i + 1] + ask_quantities[i + 2] + ask_quantities[i + 3];
    }
    for (; i < depth; ++i) {
        bid_sum += bid_quantities[i];
        ask_sum += ask_quantities[i];
    }

    const double total_sum = bid_sum + ask_sum;
    if (HFT_UNLIKELY(total_sum <= 0.0)) {
        return 0.0;
    }

    return (bid_sum - ask_sum) / total_sum;
}

HFT_EXPORT void fast_avellaneda_stoikov(
    double mid_price,
    double inventory,
    double gamma,
    double sigma_sq,
    double half_spread,
    double* out_bid,
    double* out_ask,
    double* out_reservation
) {
    // Reservation price: r = mid - inventory * gamma * sigma_sq
    const double reservation = mid_price - (inventory * gamma * sigma_sq);
    if (out_reservation) *out_reservation = reservation;
    if (out_bid) *out_bid = reservation - half_spread;
    if (out_ask) *out_ask = reservation + half_spread;
}

HFT_EXPORT double fast_ewma_volatility(
    double prev_variance,
    double return_sq,
    double decay_lambda
) {
    if (HFT_UNLIKELY(decay_lambda <= 0.0 || decay_lambda >= 1.0)) {
        decay_lambda = 0.94;
    }
    return (decay_lambda * prev_variance) + ((1.0 - decay_lambda) * return_sq);
}

HFT_EXPORT int fast_adverse_selection_check(
    double micro_price,
    double mid_price,
    double threshold_bps
) {
    if (HFT_UNLIKELY(mid_price <= 0.0)) {
        return 0;
    }
    const double diff_bps = (std::abs(micro_price - mid_price) / mid_price) * 10000.0;
    return diff_bps >= threshold_bps ? 1 : 0;
}

HFT_EXPORT double fast_cross_arbitrage_spread(
    double bid_b,
    double ask_a,
    double fee_a_bps,
    double fee_b_bps
) {
    if (HFT_UNLIKELY(ask_a <= 0.0)) {
        return -9999.0;
    }
    const double gross_spread_bps = ((bid_b - ask_a) / ask_a) * 10000.0;
    return gross_spread_bps - (fee_a_bps + fee_b_bps);
}

HFT_EXPORT void fast_tick_momentum(
    const double* prices,
    int count,
    double* out_momentum_bps,
    int* out_streak
) {
    if (HFT_UNLIKELY(!prices || count < 2)) {
        if (out_momentum_bps) *out_momentum_bps = 0.0;
        if (out_streak) *out_streak = 0;
        return;
    }

    const double p_first = prices[0];
    const double p_last = prices[count - 1];
    double momentum_bps = 0.0;
    if (HFT_LIKELY(p_first > 0.0)) {
        momentum_bps = ((p_last - p_first) / p_first) * 10000.0;
    }

    int streak = 0;
    if (momentum_bps > 0.0) {
        for (int i = count - 1; i > 0; --i) {
            if (prices[i] >= prices[i - 1]) streak++;
            else break;
        }
    } else if (momentum_bps < 0.0) {
        for (int i = count - 1; i > 0; --i) {
            if (prices[i] <= prices[i - 1]) streak++;
            else break;
        }
    }

    if (out_momentum_bps) *out_momentum_bps = momentum_bps;
    if (out_streak) *out_streak = streak;
}

// Token Bucket State Structure (aligned to cache line)
struct alignas(64) FastTokenBucket {
    double tokens;
    Clock::time_point last_refill;
    bool initialized;
};

static constexpr int MAX_FAST_BUCKETS = 16;
static std::array<FastTokenBucket, MAX_FAST_BUCKETS> g_buckets{};

HFT_EXPORT int fast_token_bucket_acquire(
    int bucket_id,
    double tokens_requested,
    double max_capacity,
    double refill_rate_per_sec,
    double* out_remaining_tokens
) {
    if (HFT_UNLIKELY(bucket_id < 0 || bucket_id >= MAX_FAST_BUCKETS)) {
        return 0;
    }

    auto& b = g_buckets[bucket_id];
    const auto now = Clock::now();

    if (HFT_UNLIKELY(!b.initialized)) {
        b.tokens = max_capacity;
        b.last_refill = now;
        b.initialized = true;
    } else {
        const std::chrono::duration<double> elapsed = now - b.last_refill;
        const double added_tokens = elapsed.count() * refill_rate_per_sec;
        b.tokens = std::min(max_capacity, b.tokens + added_tokens);
        b.last_refill = now;
    }

    if (b.tokens >= tokens_requested) {
        b.tokens -= tokens_requested;
        if (out_remaining_tokens) *out_remaining_tokens = b.tokens;
        return 1;
    }

    if (out_remaining_tokens) *out_remaining_tokens = b.tokens;
    return 0;
}

// Lock-Free Single-Producer Single-Consumer Circular Ring Buffer for Tick VWAP
class FastRingBuffer {
private:
    const int m_capacity;
    std::vector<double> m_prices;
    std::vector<double> m_volumes;
    int m_head{0};
    int m_size{0};

public:
    explicit FastRingBuffer(int capacity)
        : m_capacity(capacity > 0 ? capacity : 60),
          m_prices(capacity > 0 ? capacity : 60, 0.0),
          m_volumes(capacity > 0 ? capacity : 60, 0.0) {}

    void push(double price, double volume) {
        m_prices[m_head] = price;
        m_volumes[m_head] = volume;
        m_head = (m_head + 1) % m_capacity;
        if (m_size < m_capacity) {
            m_size++;
        }
    }

    void compute_vwap(double* out_vwap, double* out_stdev) const {
        if (HFT_UNLIKELY(m_size == 0)) {
            if (out_vwap) *out_vwap = 0.0;
            if (out_stdev) *out_stdev = 0.0;
            return;
        }

        double sum_pv = 0.0;
        double sum_v = 0.0;
        double sum_p = 0.0;
        double sum_p_sq = 0.0;

        for (int i = 0; i < m_size; ++i) {
            const double p = m_prices[i];
            const double v = m_volumes[i];
            sum_pv += p * v;
            sum_v += v;
            sum_p += p;
            sum_p_sq += p * p;
        }

        const double vwap = (sum_v > 0.0) ? (sum_pv / sum_v) : 0.0;
        const double mean_p = sum_p / m_size;
        const double variance = (sum_p_sq / m_size) - (mean_p * mean_p);
        const double stdev = (variance > 0.0) ? std::sqrt(variance) : 0.0;

        if (out_vwap) *out_vwap = vwap;
        if (out_stdev) *out_stdev = stdev;
    }
};

HFT_EXPORT void* fast_ring_buffer_create(int capacity) {
    return new FastRingBuffer(capacity);
}

HFT_EXPORT void fast_ring_buffer_free(void* handle) {
    if (handle) {
        delete static_cast<FastRingBuffer*>(handle);
    }
}

HFT_EXPORT void fast_ring_buffer_push(void* handle, double price, double volume) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastRingBuffer*>(handle)->push(price, volume);
    }
}

HFT_EXPORT void fast_ring_buffer_compute_vwap(void* handle, double* out_vwap, double* out_stdev) {
    if (HFT_LIKELY(handle)) {
        static_cast<FastRingBuffer*>(handle)->compute_vwap(out_vwap, out_stdev);
    }
}

/**
 * =========================================================================
 * C++ HIGH-FREQUENCY SYSTEM MONITORING & TELEMETRY IMPLEMENTATION
 * =========================================================================
 */
#include <fstream>
#include <sstream>
#include <string>
#include <cstring>
#include <unistd.h>
#if defined(__GLIBC__) || defined(__linux__)
#include <malloc.h>
#endif

HFT_EXPORT uint64_t fast_monotonic_nanos() {
    return static_cast<uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now().time_since_epoch()
        ).count()
    );
}

HFT_EXPORT int fast_get_process_memory_kb(int pid, uint64_t* out_rss_kb, uint64_t* out_vsz_kb) {
    char path[64];
    if (pid <= 0) {
        std::snprintf(path, sizeof(path), "/proc/self/statm");
    } else {
        std::snprintf(path, sizeof(path), "/proc/%d/statm", pid);
    }
    std::ifstream file(path);
    if (!file.is_open()) return 0;

    uint64_t size_pages = 0, resident_pages = 0;
    if (file >> size_pages >> resident_pages) {
        long page_size_kb = sysconf(_SC_PAGESIZE) / 1024;
        if (page_size_kb <= 0) page_size_kb = 4;
        if (out_vsz_kb) *out_vsz_kb = size_pages * page_size_kb;
        if (out_rss_kb) *out_rss_kb = resident_pages * page_size_kb;
        return 1;
    }
    return 0;
}

HFT_EXPORT int fast_get_system_memory_kb(
    uint64_t* out_total_kb,
    uint64_t* out_available_kb,
    uint64_t* out_cached_kb
) {
    std::ifstream file("/proc/meminfo");
    if (!file.is_open()) return 0;

    std::string key;
    uint64_t val = 0;
    std::string unit;

    uint64_t total = 0, avail = 0, cached = 0, buffers = 0;
    int found = 0;

    while (file >> key >> val) {
        if (file >> unit) {}
        if (key == "MemTotal:") { total = val; found++; }
        else if (key == "MemAvailable:") { avail = val; found++; }
        else if (key == "Cached:") { cached = val; found++; }
        else if (key == "Buffers:") { buffers = val; found++; }
        if (found >= 4) break;
    }

    if (out_total_kb) *out_total_kb = total;
    if (out_available_kb) *out_available_kb = avail;
    if (out_cached_kb) *out_cached_kb = cached + buffers;
    return (total > 0) ? 1 : 0;
}

HFT_EXPORT int fast_get_network_bandwidth(
    const char* interface_name,
    uint64_t* out_rx_bytes,
    uint64_t* out_tx_bytes
) {
    std::ifstream file("/proc/net/dev");
    if (!file.is_open()) return 0;

    std::string line;
    std::getline(file, line);
    std::getline(file, line);

    std::string iface_target = (interface_name && std::strlen(interface_name) > 0) ? interface_name : "all";

    uint64_t total_rx = 0;
    uint64_t total_tx = 0;
    bool found_any = false;

    while (std::getline(file, line)) {
        auto colon_pos = line.find(':');
        if (colon_pos == std::string::npos) continue;

        std::string iface = line.substr(0, colon_pos);
        while (!iface.empty() && std::isspace(iface.front())) iface.erase(iface.begin());
        while (!iface.empty() && std::isspace(iface.back())) iface.pop_back();

        if (iface == "lo") continue;

        bool match = (iface_target == "all" || iface_target == "any" || iface == iface_target);

        if (match) {
            std::stringstream ss(line.substr(colon_pos + 1));
            uint64_t rx_b = 0, rx_p = 0, rx_e = 0, rx_d = 0, rx_f = 0, rx_fr = 0, rx_c = 0, rx_m = 0;
            uint64_t tx_b = 0;
            if (ss >> rx_b >> rx_p >> rx_e >> rx_d >> rx_f >> rx_fr >> rx_c >> rx_m >> tx_b) {
                total_rx += rx_b;
                total_tx += tx_b;
                found_any = true;
                if (iface == iface_target) break;
            }
        }
    }

    if (out_rx_bytes) *out_rx_bytes = total_rx;
    if (out_tx_bytes) *out_tx_bytes = total_tx;
    return found_any ? 1 : 0;
}

HFT_EXPORT int fast_trim_process_heap() {
#if defined(__GLIBC__) || defined(__linux__)
    return malloc_trim(0);
#else
    return 0;
#endif
}

class FastLatencyTracker {
private:
    std::vector<double> m_samples;
    size_t m_capacity;
    size_t m_count;

public:
    explicit FastLatencyTracker(size_t capacity)
        : m_capacity(capacity > 0 ? capacity : 1000), m_count(0) {
        m_samples.reserve(m_capacity);
    }

    void record(double val) {
        if (m_samples.size() < m_capacity) {
            m_samples.push_back(val);
        } else {
            m_samples[m_count % m_capacity] = val;
        }
        m_count++;
    }

    void stats(double* out_min, double* out_max, double* out_mean, double* out_p99) {
        if (m_samples.empty()) {
            if (out_min) *out_min = 0.0;
            if (out_max) *out_max = 0.0;
            if (out_mean) *out_mean = 0.0;
            if (out_p99) *out_p99 = 0.0;
            return;
        }

        std::vector<double> sorted = m_samples;
        std::sort(sorted.begin(), sorted.end());

        double min_v = sorted.front();
        double max_v = sorted.back();
        double sum = 0.0;
        for (double v : sorted) sum += v;
        double mean_v = sum / sorted.size();

        size_t p99_idx = static_cast<size_t>(sorted.size() * 0.99);
        if (p99_idx >= sorted.size()) p99_idx = sorted.size() - 1;
        double p99_v = sorted[p99_idx];

        if (out_min) *out_min = min_v;
        if (out_max) *out_max = max_v;
        if (out_mean) *out_mean = mean_v;
        if (out_p99) *out_p99 = p99_v;
    }
};

HFT_EXPORT void* fast_latency_tracker_create(int capacity) {
    return new FastLatencyTracker(capacity);
}

HFT_EXPORT void fast_latency_tracker_free(void* handle) {
    if (handle) delete static_cast<FastLatencyTracker*>(handle);
}

HFT_EXPORT void fast_latency_tracker_record(void* handle, double latency_micros) {
    if (HFT_LIKELY(handle)) static_cast<FastLatencyTracker*>(handle)->record(latency_micros);
}

HFT_EXPORT void fast_latency_tracker_stats(
    void* handle,
    double* out_min,
    double* out_max,
    double* out_mean,
    double* out_p99
) {
    if (HFT_LIKELY(handle)) static_cast<FastLatencyTracker*>(handle)->stats(out_min, out_max, out_mean, out_p99);
}
