/**
 * TANGO HFT NATIVE ACCELERATION ENGINE
 * Ultra-Low Latency C++20 Core for Order Book Imbalance, Micro-Price,
 * Avellaneda-Stoikov Inventory Skewing, Adverse Selection Protection,
 * Fast EWMA Volatility, and Lock-Free Ring Buffers.
 */

#ifndef TANGO_FAST_HFT_CORE_H
#define TANGO_FAST_HFT_CORE_H

/* Cross-platform export macro for Windows (MSVC/MinGW) & Linux/macOS (GCC/Clang) */
#if defined(_WIN32) || defined(__CYGWIN__)
  #ifdef __cplusplus
    #define HFT_EXPORT extern "C" __declspec(dllexport)
  #else
    #define HFT_EXPORT __declspec(dllexport)
  #endif
#else
  #if defined(__GNUC__) && __GNUC__ >= 4
    #ifdef __cplusplus
      #define HFT_EXPORT extern "C" __attribute__((visibility("default")))
    #else
      #define HFT_EXPORT __attribute__((visibility("default")))
    #endif
  #else
    #ifdef __cplusplus
      #define HFT_EXPORT extern "C"
    #else
      #define HFT_EXPORT
    #endif
  #endif
#endif

/* Cross-platform branch prediction optimization */
#if defined(_MSC_VER)
  #define HFT_LIKELY(x)   (x)
  #define HFT_UNLIKELY(x) (x)
#else
  #define HFT_LIKELY(x)   __builtin_expect(!!(x), 1)
  #define HFT_UNLIKELY(x) __builtin_expect(!!(x), 0)
#endif

#include <stdint.h>
#include <stdbool.h>

/**
 * Calculates queue-weighted micro-price in ~10ns:
 * P_micro = (Q_bid * P_ask + Q_ask * P_bid) / (Q_bid + Q_ask)
 */
HFT_EXPORT double fast_micro_price(
    double best_bid_price,
    double best_bid_qty,
    double best_ask_price,
    double best_ask_qty
);

/**
 * Calculates Order Book Imbalance (OBI) across top depth levels in ~20ns:
 * OBI = (Sum(Q_bids) - Sum(Q_asks)) / (Sum(Q_bids) + Sum(Q_asks))
 */
HFT_EXPORT double fast_order_book_imbalance(
    const double* bid_quantities,
    const double* ask_quantities,
    int depth
);

/**
 * Computes Avellaneda-Stoikov Reservation Price and Inventory-Skewed Quotes:
 * r = mid - inventory * gamma * sigma_sq
 * bid = r - half_spread
 * ask = r + half_spread
 */
HFT_EXPORT void fast_avellaneda_stoikov(
    double mid_price,
    double inventory,
    double gamma,
    double sigma_sq,
    double half_spread,
    double* out_bid,
    double* out_ask,
    double* out_reservation
);

/**
 * Rolling EWMA Variance / Volatility update (~1ns):
 * sigma_sq_new = lambda * prev_variance + (1 - lambda) * (return_sq)
 */
HFT_EXPORT double fast_ewma_volatility(
    double prev_variance,
    double return_sq,
    double decay_lambda
);

/**
 * Adverse Selection & Order Flow Toxicity check (~2ns):
 * Checks whether micro-price skew indicates toxic taker flow sweeping the book.
 * Returns 1 (toxic - widen/pull quotes), 0 (safe).
 */
HFT_EXPORT int fast_adverse_selection_check(
    double micro_price,
    double mid_price,
    double threshold_bps
);

/**
 * Cross-Exchange Net Arbitrage Spread in BPS (~2ns):
 * net_spread = ((bid_b - ask_a) / ask_a) * 10000 - (fee_a_bps + fee_b_bps)
 */
HFT_EXPORT double fast_cross_arbitrage_spread(
    double bid_b,
    double ask_a,
    double fee_a_bps,
    double fee_b_bps
);

/**
 * High-Frequency Tick Momentum & Directional Streak:
 * Evaluates instantaneous velocity in bps and consecutive directional streak.
 */
HFT_EXPORT void fast_tick_momentum(
    const double* prices,
    int count,
    double* out_momentum_bps,
    int* out_streak
);

/**
 * Atomic Sub-Microsecond Token Bucket Check & Debit.
 * Returns 1 if acquired, 0 if rate-limited.
 */
HFT_EXPORT int fast_token_bucket_acquire(
    int bucket_id,
    double tokens_requested,
    double max_capacity,
    double refill_rate_per_sec,
    double* out_remaining_tokens
);

/**
 * Cache-aligned Rolling VWAP & Standard Deviation Ring Buffer.
 */
HFT_EXPORT void* fast_ring_buffer_create(int capacity);
HFT_EXPORT void fast_ring_buffer_free(void* handle);
HFT_EXPORT void fast_ring_buffer_push(void* handle, double price, double volume);
HFT_EXPORT void fast_ring_buffer_compute_vwap(void* handle, double* out_vwap, double* out_stdev);

/**
 * =========================================================================
 * C++ HIGH-FREQUENCY SYSTEM MONITORING & TELEMETRY
 * =========================================================================
 */

/**
 * High-precision 64-bit nanosecond monotonic clock (~5ns).
 */
HFT_EXPORT uint64_t fast_monotonic_nanos();

/**
 * Ultra-fast process memory inspection via /proc/statm (~1us).
 */
HFT_EXPORT int fast_get_process_memory_kb(int pid, uint64_t* out_rss_kb, uint64_t* out_vsz_kb);

/**
 * Ultra-fast system RAM & Page Cache inspection via /proc/meminfo (~2us).
 */
HFT_EXPORT int fast_get_system_memory_kb(
    uint64_t* out_total_kb,
    uint64_t* out_available_kb,
    uint64_t* out_cached_kb
);

/**
 * High-speed network bandwidth inspection via /proc/net/dev (~3us).
 */
HFT_EXPORT int fast_get_network_bandwidth(
    const char* interface_name,
    uint64_t* out_rx_bytes,
    uint64_t* out_tx_bytes
);

/**
 * Invokes glibc heap compaction (malloc_trim) to return unused memory to OS.
 * Returns 1 if memory was released, 0 otherwise.
 */
HFT_EXPORT int fast_trim_process_heap();

/**
 * Rolling Microsecond Latency Tracker & Profiler.
 */
HFT_EXPORT void* fast_latency_tracker_create(int capacity);
HFT_EXPORT void fast_latency_tracker_free(void* handle);
HFT_EXPORT void fast_latency_tracker_record(void* handle, double latency_micros);
HFT_EXPORT void fast_latency_tracker_stats(
    void* handle,
    double* out_min,
    double* out_max,
    double* out_mean,
    double* out_p99
);

#endif // TANGO_FAST_HFT_CORE_H
