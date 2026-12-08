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
#include <stddef.h>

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
 * Deterministic Idempotent Client Order ID Generator (~12ns):
 * Formats a unique, sequence-packed, exchange-safe client_order_id into out_buf:
 * Format: {prefix}_{session_id:04x}_{timestamp_hex}_{seq:06x} (max 32 chars)
 * Ensures total idempotency: retried network packets reuse identical IDs.
 */
HFT_EXPORT int fast_generate_client_order_id(
    const char* prefix,
    uint32_t session_id,
    char* out_buf,
    size_t buf_len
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
 * Ultra-fast C++ TCP socket scanner via /proc/net/tcp and /proc/net/tcp6 (~5us).
 */
HFT_EXPORT int fast_scan_tcp_sockets(
    uint32_t* out_listen,
    uint32_t* out_established,
    uint32_t* out_time_wait,
    uint32_t* out_close_wait,
    uint32_t* out_total
);

/**
 * Ultra-fast C++ filesystem and inode telemetry via POSIX statvfs (~1us).
 */
HFT_EXPORT int fast_get_storage_and_inodes(
    const char* path,
    uint64_t* out_total_mb,
    uint64_t* out_used_mb,
    uint64_t* out_free_mb,
    double* out_used_pct,
    uint64_t* out_total_inodes,
    uint64_t* out_free_inodes,
    double* out_inode_used_pct
);

/**
 * Ultra-fast C++ process inspection via /proc/[pid]/status and /proc/[pid]/fd (~2us).
 */
HFT_EXPORT int fast_scan_process_procfs(
    int pid,
    int* out_threads,
    uint64_t* out_rss_kb,
    uint64_t* out_vsz_kb,
    int* out_open_fds,
    int* out_is_zombie,
    char* out_state,
    int state_buf_len
);

/**
 * Ultra-fast file size in KB via POSIX stat (~1us).
 */
HFT_EXPORT int64_t fast_get_file_size_kb(const char* filepath);

/**
 * POSIX priority / renicing for critical HFT real-time threads.
 */
HFT_EXPORT int fast_renice_process(int pid, int nice_level);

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

/**
 * =========================================================================
 * C++ HIGH-FREQUENCY MARKET DATA SENTIMENT & PORTFOLIO SECURITY GATES
 * =========================================================================
 */

/**
 * Ultra-fast Multi-Factor Market Sentiment Scorer (< 15ns):
 * Fuses order flow CVD velocity, OBI skew, funding rate bias, and news blackout status.
 * Returns normalized score in [-1.0 (Extremely Bearish/Hostile), +1.0 (Bullish)].
 * If news_blackout_active == 1, returns -1.0 to enforce quoting freeze.
 */
HFT_EXPORT double fast_compute_sentiment_score(
    double cvd_velocity,
    double order_book_imbalance,
    double funding_rate_bias,
    int news_blackout_active
);

/**
 * Ultra-fast Pre-Trade Portfolio Security & Micro-Capital Gate (< 10ns):
 * Enforces:
 * 1. Stage Gate: Rejects LIVE execution if strategy_stage < 4 (1=Backtest, 2=Demo, 3=Live-Parity, 4=Live).
 * 2. Binance Min Notional: Rejects if notional < 5.0 USD.
 * 3. Micro-Capital Protection: Rejects if notional > account_equity * 0.90 ($30 base).
 * 4. Maximum Loss Cap: Rejects if risk (entry - stop_loss) > account_equity * 0.02 (max 2% loss).
 * Returns: 1 if approved, 0 if blocked, and sets out_allowed_notional.
 */
HFT_EXPORT int fast_portfolio_security_gate(
    double account_equity,
    double order_notional,
    double proposed_price,
    double stop_loss_price,
    int strategy_stage,
    double* out_allowed_notional
);

/**
 * High-Speed C++ Pre-Trade Risk Guard Engine (< 15ns):
 * Enforces hard machine-level pre-trade boundary checks before orders leave the machine:
 * 1. Zero/negative price or quantity invariant
 * 2. Stage gate approval (stage 4 required for Live execution)
 * 3. Minimum exchange notional rule ($5.00 min)
 * 4. Maximum single-order notional (<= 25% account equity)
 * 5. Maximum total position notional (<= 90% account equity)
 * 6. Daily drawdown circuit breaker (loss >= max_daily_loss_pct)
 * 7. Fat-finger price deviation check (order_price vs mid_price <= max_price_deviation_bps)
 * 8. Order velocity rate limit check (token bucket throttle)
 */
struct FastPreTradeParams {
    double account_equity;
    double max_order_notional_pct;  // e.g. 0.25 (25% max per order)
    double max_position_notional;   // e.g. 0.90 * equity
    double max_daily_loss_pct;      // e.g. 0.03 (3% circuit breaker)
    double daily_realized_loss;     // e.g. current loss in USDT
    double max_price_deviation_bps; // e.g. 200 bps (2.0% fat-finger limit)
    double mid_price;               // current top-of-book mid price
    int max_orders_per_sec;         // rate limit throttle (e.g. 10)
    int strategy_stage;             // 1=Backtest, 2=Demo, 3=Live-Parity, 4=Live
};

HFT_EXPORT int fast_pre_trade_risk_check(
    const struct FastPreTradeParams* params,
    double order_price,
    double order_qty,
    int is_buy,
    char* out_reject_reason,
    size_t reason_buf_len
);

/**
 * Ultra-fast Formulaic Micro-Alphas Vectorized Computation (< 40ns):
 * Computes Alpha 006, 012, 041, GTJA 019, and Amihud Illiquidity over tick arrays.
 */
HFT_EXPORT void fast_compute_micro_alphas(
    const double* mids,
    const double* volumes,
    int count,
    double* out_alpha_006,
    double* out_alpha_012,
    double* out_alpha_041,
    double* out_gtja_019,
    double* out_amihud_illiq
);

/**
 * =========================================================================
 * QUANTLIB-INSPIRED HIGH-PRECISION MATHEMATICAL & DERIVATIVE PRICING ENGINES
 * =========================================================================
 */

/**
 * QuantLib Garman-Klass Volatility Estimator (< 8ns):
 * 8x statistically more efficient than close-to-close estimators.
 * sigma_sq = (1/N) * sum( 0.5 * (ln(H/L))^2 - (2*ln(2) - 1) * (ln(C/O))^2 )
 */
HFT_EXPORT double fast_garman_klass_volatility(
    const double* opens,
    const double* highs,
    const double* lows,
    const double* closes,
    int count
);

/**
 * QuantLib Double-Barrier Hit Probability Calculator (< 12ns):
 * Computes exact continuous-time probability of hitting Take-Profit before Stop-Loss.
 * S: spot price, H: upper barrier (TP), L: lower barrier (SL), mu: drift, sigma: vol.
 */
HFT_EXPORT void fast_double_barrier_hit_probability(
    double spot,
    double take_profit,
    double stop_loss,
    double drift,
    double volatility,
    double* out_tp_prob,
    double* out_sl_prob
);

/**
 * QuantLib Analytic Black-Scholes-Merton & 6 Greeks Calculator (< 25ns):
 * Computes Price, Delta, Gamma, Vega, Theta, and Vanna in a single vectorized pass.
 * is_call: 1 for Call, 0 for Put.
 */
HFT_EXPORT void fast_black_scholes_greeks(
    double spot,
    double strike,
    double rate,
    double dividend_yield,
    double volatility,
    double time_years,
    int is_call,
    double* out_price,
    double* out_delta,
    double* out_gamma,
    double* out_vega,
    double* out_theta,
    double* out_vanna
);

/**
 * QuantLib Streaming GARCH(1,1) Volatility Forecaster (< 2ns):
 * sigma_{t+1}^2 = omega + alpha * return_sq + beta * sigma_t^2
 */
HFT_EXPORT double fast_garch11_update(
    double last_variance,
    double latest_return_sq,
    double omega,
    double alpha,
    double beta
);

/**
 * QuantLib Newton-Raphson Implied Volatility (IV) Root Solver (< 80ns):
 * Iteratively solves V_target - V_BS(sigma) = 0 using analytical Vega derivative.
 * Returns solved IV in [0.001, 10.0].
 */
HFT_EXPORT double fast_implied_volatility_solver(
    double target_price,
    double spot,
    double strike,
    double rate,
    double time_years,
    int is_call
);

/**
 * =========================================================================
 * 6 C++ / HFT REPOSITORIES UPGRADE PACKAGES
 * =========================================================================
 */

// Package 1: Sub-Microsecond Shadow Matching Engine (enewhuis/liquibook)
HFT_EXPORT void* fast_shadow_matcher_create();
HFT_EXPORT void fast_shadow_matcher_free(void* handle);
HFT_EXPORT void fast_shadow_matcher_add_order(
    void* handle,
    uint64_t order_id,
    int side,
    double price,
    double quantity,
    double current_queue_volume
);
HFT_EXPORT void fast_shadow_matcher_on_trade(
    void* handle,
    double trade_price,
    double trade_qty,
    int trade_side
);
HFT_EXPORT void fast_shadow_matcher_on_depth(
    void* handle,
    double best_bid,
    double best_ask,
    double bid_depth,
    double ask_depth
);
HFT_EXPORT int fast_shadow_matcher_get_order_status(
    void* handle,
    uint64_t order_id,
    double* out_filled_qty,
    double* out_remaining_qty,
    double* out_vol_ahead,
    int* out_is_filled,
    int* out_adverse_flag
);

// Package 2: Asynchronous Lock-Free Ring Buffer Logger (gabime/spdlog & priyanshscpp/Cpp-HFT)
HFT_EXPORT void* fast_async_logger_create(int capacity);
HFT_EXPORT void fast_async_logger_free(void* handle);
HFT_EXPORT int fast_async_logger_push(
    void* handle,
    uint64_t timestamp_ns,
    int event_type,
    int side,
    double price,
    double quantity,
    double notional,
    const char* symbol,
    const char* text
);
HFT_EXPORT size_t fast_async_logger_size(void* handle);
HFT_EXPORT uint64_t fast_async_logger_dropped(void* handle);

// Package 3: Fixed-Size SIMD Covariance & Dynamic Beta Engine (PX4/eigen & armadillo)
HFT_EXPORT void fast_simd_covariance_matrix(
    const double* returns_flat,
    int num_assets,
    int num_observations,
    double* out_cov_flat
);
HFT_EXPORT double fast_dynamic_beta(
    const double* asset_returns,
    const double* benchmark_returns,
    int count
);

// Package 4: Native C++ TA-Lib Core Indicators (TA-Lib/ta-lib)
HFT_EXPORT double fast_atr(
    const double* highs,
    const double* lows,
    const double* closes,
    int count,
    int period
);
HFT_EXPORT double fast_rsi(
    const double* closes,
    int count,
    int period
);
HFT_EXPORT void fast_bollinger_bands(
    const double* closes,
    int count,
    int period,
    double num_std,
    double* out_upper,
    double* out_mid,
    double* out_lower,
    double* out_pct_b
);
HFT_EXPORT int fast_candlestick_reversal(
    double open,
    double high,
    double low,
    double close
);

// Package 5: Custom Zero-Copy Micro-JSON Tick Stream Decapsulator (priyanshscpp/Cpp-HFT)
HFT_EXPORT int fast_parse_book_ticker(
    const char* json_str,
    int len,
    double* out_bid,
    double* out_ask,
    double* out_bid_qty,
    double* out_ask_qty
);

// Package 6: Dual-Stream A/B Feed Arbitrator & Sequence Deduplicator
HFT_EXPORT void* fast_feed_arbitrator_create();
HFT_EXPORT void fast_feed_arbitrator_free(void* handle);
HFT_EXPORT int fast_feed_arbitrator_ingest(
    void* handle,
    char feed_id,
    uint64_t sequence_id,
    uint64_t arrival_ns,
    double bid,
    double ask,
    double bid_qty,
    double ask_qty
);
HFT_EXPORT void fast_feed_arbitrator_stats(
    void* handle,
    uint64_t* out_a_wins,
    uint64_t* out_b_wins,
    uint64_t* out_dropped
);

// Package 7: Pre-Allocated Fast Cryptographic Signing & Stack Serialization
HFT_EXPORT int fast_serialize_order_json(
    char* out_buf,
    size_t buf_len,
    const char* symbol,
    const char* side,
    const char* order_type,
    double price,
    double qty,
    const char* client_order_id,
    const char* time_in_force
);

HFT_EXPORT int fast_hmac_sha256_hex(
    const char* key,
    int key_len,
    const char* data,
    int data_len,
    char* out_hex_sig,
    size_t out_hex_len
);

// Package 8: POSIX Shared Memory Seqlock Snapshot Interface
HFT_EXPORT void* fast_seqlock_create();
HFT_EXPORT void  fast_seqlock_free(void* handle);
HFT_EXPORT void  fast_seqlock_write(
    void* handle,
    uint64_t sequence_id,
    uint64_t timestamp_ns,
    double best_bid_price,
    double best_bid_qty,
    double best_ask_price,
    double best_ask_qty,
    double micro_price,
    double imbalance,
    const char* symbol,
    uint32_t flags
);
HFT_EXPORT int fast_seqlock_read(
    void* handle,
    uint64_t* out_sequence_id,
    uint64_t* out_timestamp_ns,
    double* out_best_bid_price,
    double* out_best_bid_qty,
    double* out_best_ask_price,
    double* out_best_ask_qty,
    double* out_micro_price,
    double* out_imbalance,
    char* out_symbol,
    uint32_t* out_flags
);

// Package 9: Institutional Pre-Trade Risk Engine (MiFID II RTS 6 & SEC Rule 15c3-5)
HFT_EXPORT void* fast_institutional_risk_create();
HFT_EXPORT void  fast_institutional_risk_free(void* handle);
HFT_EXPORT void  fast_institutional_risk_set_limits(
    void* handle,
    double max_otr_count,
    double max_otr_volume,
    double max_burn_loss_10s,
    double max_burn_loss_60s,
    uint32_t max_duplicate_orders,
    double luld_sigma_k,
    double max_order_notional
);
HFT_EXPORT void  fast_institutional_risk_update_market(void* handle, double mid_price);
HFT_EXPORT void  fast_institutional_risk_on_fill(void* handle, uint64_t now_ns, double trade_qty, double cumulative_pnl);
HFT_EXPORT int   fast_institutional_risk_evaluate(
    void* handle,
    uint64_t now_ns,
    uint32_t symbol_id,
    int32_t side,
    double price,
    double quantity,
    int is_reduce_only
);
HFT_EXPORT void  fast_institutional_risk_trigger_hard_kill(void* handle);
HFT_EXPORT void  fast_institutional_risk_trigger_soft_kill(void* handle);
HFT_EXPORT void  fast_institutional_risk_reset_hard_kill(void* handle);
HFT_EXPORT void  fast_institutional_risk_reset_soft_kill(void* handle);
HFT_EXPORT void  fast_institutional_risk_get_otr_stats(
    void* handle,
    double* out_count_otr,
    double* out_vol_otr,
    uint32_t* out_msgs,
    uint32_t* out_trades
);

// Package 10: Micro-Architectural & Bare-Metal Hardware Abstraction
HFT_EXPORT void* fast_hugepage_alloc(size_t bytes);
HFT_EXPORT void  fast_hugepage_free(void* ptr, size_t bytes);
HFT_EXPORT const char* fast_test_transport_policy(int transport_type);

// Package 11: Precision Timekeeping & Nanosecond Telemetry Engine
HFT_EXPORT void*    fast_precision_time_create();
HFT_EXPORT void     fast_precision_time_free(void* handle);
HFT_EXPORT uint64_t fast_precision_time_get_tsc(void* handle);
HFT_EXPORT uint64_t fast_precision_time_cycles_to_ns(void* handle, uint64_t cycles);
HFT_EXPORT double   fast_precision_time_get_tsc_ghz(void* handle);
HFT_EXPORT uint64_t fast_precision_time_next_trace_id(void* handle);
HFT_EXPORT void     fast_precision_time_get_clock_status(
    void* handle,
    double* out_offset_us,
    double* out_dispersion_us,
    int* out_is_ptp,
    int* out_healthy,
    char* out_source
);
HFT_EXPORT void     fast_precision_time_set_clock_status(
    void* handle,
    double offset_us,
    double dispersion_us,
    int is_ptp,
    const char* source
);

// Package 12: C++ & Python Watchdog Heartbeat & Zero-Copy SBE Serialization
HFT_EXPORT void*    fast_ipc_watchdog_create(uint64_t timeout_ns);
HFT_EXPORT void     fast_ipc_watchdog_free(void* handle);
HFT_EXPORT void     fast_ipc_watchdog_pulse(void* handle, uint64_t now_ns);
HFT_EXPORT int      fast_ipc_watchdog_evaluate(void* handle, uint64_t now_ns);
HFT_EXPORT int      fast_ipc_watchdog_is_frozen(void* handle);
HFT_EXPORT uint32_t fast_ipc_watchdog_cancellation_trips(void* handle);

HFT_EXPORT int fast_sbe_encode_order(
    char* out_buf,
    size_t buf_len,
    uint64_t trace_id,
    uint64_t timestamp_ns,
    uint32_t symbol_id,
    int32_t side,
    double price,
    double quantity,
    uint32_t flags
);

HFT_EXPORT int fast_sbe_decode_order(
    const char* in_buf,
    size_t len,
    uint64_t* out_trace_id,
    uint64_t* out_timestamp_ns,
    uint32_t* out_symbol_id,
    int32_t* out_side,
    double* out_price,
    double* out_quantity,
    uint32_t* out_flags
);

// Package 13: Institutional Post-Trade Transaction Cost Analysis (TCA) & Markout Engine
HFT_EXPORT void fast_tca_calc_implementation_shortfall(
    double execution_price,
    double arrival_mid_price,
    double exchange_recv_mid_price,
    int32_t side,
    double* out_total_bps,
    double* out_delay_bps,
    double* out_impact_bps,
    int* out_is_price_improved
);

HFT_EXPORT void* fast_tca_engine_create();
HFT_EXPORT void  fast_tca_engine_free(void* handle);

HFT_EXPORT void fast_tca_record_fill(
    void* handle,
    uint64_t fill_id,
    uint64_t trace_id,
    uint32_t symbol_id,
    int32_t side,
    int is_maker,
    double fill_price,
    double fill_qty,
    uint64_t fill_timestamp_ns,
    uint64_t tick_to_trade_latency_ns,
    int vol_regime,
    double arrival_mid_price,
    double exchange_recv_mid_price
);

HFT_EXPORT void fast_tca_record_passive_order_lifecycle(
    void* handle,
    uint64_t order_id,
    uint64_t placement_ns,
    uint64_t terminal_ns,
    double queue_depth_ahead_btc,
    int is_filled
);

HFT_EXPORT void fast_tca_update_mid_price(
    void* handle,
    uint32_t symbol_id,
    double current_mid,
    uint64_t current_timestamp_ns
);

HFT_EXPORT int fast_tca_get_markout_summary(
    void* handle,
    int filter_maker_only,
    int filter_vol_regime,
    int latency_decile_filter,
    uint64_t* out_horizons_ms,
    double* out_avg_bps,
    double* out_toxic_ratio,
    uint32_t* out_counts,
    int max_horizons
);

HFT_EXPORT int fast_tca_get_queue_depth_summary(
    void* handle,
    uint32_t* out_total_orders,
    uint32_t* out_filled_orders,
    uint32_t* out_cancelled_orders,
    double* out_fill_rates,
    double* out_avg_time_ms,
    double* out_p50_time_ms,
    double* out_p95_time_ms,
    int num_buckets
);

// Inventory Aging & Progressive Time-Decay Exit
HFT_EXPORT void* fast_inventory_aging_create(
    double intended_sec,
    double decay_start_sec,
    double emergency_sec,
    double half_life
);
HFT_EXPORT void fast_inventory_aging_free(void* handle);

HFT_EXPORT void fast_inventory_aging_record_closed(void* handle, double holding_duration_sec);

HFT_EXPORT void fast_inventory_aging_get_distribution(
    void* handle,
    double* out_p50_sec,
    double* out_p95_sec,
    double* out_mean_sec
);

HFT_EXPORT void fast_inventory_aging_evaluate_exit(
    void* handle,
    int32_t position_side,
    double entry_price,
    double initial_target_price,
    double current_mid,
    double holding_time_sec,
    double* out_adjusted_exit_price,
    int* out_emergency_market_exit
);

// Package 14: Tier-1 Deterministic Simulation Testing (DST), OMS Model Checking & Double-Entry Ledger
HFT_EXPORT void*    fast_dst_prng_create(uint64_t seed);
HFT_EXPORT void     fast_dst_prng_free(void* handle);
HFT_EXPORT uint64_t fast_dst_prng_next_u64(void* handle);
HFT_EXPORT double   fast_dst_prng_next_double(void* handle);

HFT_EXPORT int fast_dst_fuzz_validate_payload(
    double price,
    double quantity,
    uint64_t sequence_id,
    uint64_t expected_seq,
    char* out_reason,
    int max_reason_len
);

HFT_EXPORT int fast_oms_model_check_transition(
    int current_state,
    int event,
    int* out_next_state,
    int* out_is_terminal
);

HFT_EXPORT void* fast_double_entry_create(double initial_equity_usd);
HFT_EXPORT void  fast_double_entry_free(void* handle);

HFT_EXPORT void fast_double_entry_record_trade(
    void* handle,
    double fill_price,
    double fill_qty,
    double fee_usd,
    double realized_pnl_usd
);

HFT_EXPORT void fast_double_entry_record_funding(void* handle, double funding_usd);
HFT_EXPORT void fast_double_entry_update_unrealized(void* handle, double unrealized_usd);
HFT_EXPORT int  fast_double_entry_is_halted(void* handle);

HFT_EXPORT void fast_double_entry_get_balances(
    void* handle,
    double* out_equity,
    double* out_realized,
    double* out_fees,
    double* out_funding,
    double* out_unrealized
);

// Package 15: Micro-Architectural Silicon & Memory-Bus Optimization Engine
HFT_EXPORT void*  fast_soa_book_create();
HFT_EXPORT void   fast_soa_book_free(void* handle);
HFT_EXPORT void   fast_soa_book_update_bid(void* handle, double price, double qty, uint32_t order_cnt);
HFT_EXPORT void   fast_soa_book_update_ask(void* handle, double price, double qty, uint32_t order_cnt);
HFT_EXPORT void   fast_soa_book_get_bbo(void* handle, double* out_bid, double* out_ask, double* out_mid);

HFT_EXPORT int    fast_mlockall_lock_memory();
HFT_EXPORT void   fast_pretouch_pages(void* ptr, size_t size_bytes);

HFT_EXPORT void*  fast_batched_transceiver_create();
HFT_EXPORT void   fast_batched_transceiver_free(void* handle);
HFT_EXPORT int    fast_batched_transceiver_stage(void* handle, const char* data, size_t len);
HFT_EXPORT size_t fast_batched_transceiver_flush(void* handle, int fd);

HFT_EXPORT void fast_get_microarch_stats(
    double* out_l1_hit,
    double* out_branch_hit,
    int* out_lto,
    int* out_pgo,
    int* out_mlockall,
    int* out_avx2
);

// Package 16: Concurrency Hygiene, CPU Affinity Isolation & Thread-Local PRNG
HFT_EXPORT int      fast_set_thread_affinity(const int* cpu_ids, size_t count);
HFT_EXPORT int      fast_is_thread_isolated_from_trading();
HFT_EXPORT uint64_t fast_get_thread_affinity_mask();

HFT_EXPORT void* fast_immortal_symbols_create();
HFT_EXPORT void  fast_immortal_symbols_free(void* handle);
HFT_EXPORT int   fast_immortal_symbols_lookup(
    void* handle,
    uint32_t symbol_id,
    char* out_name,
    int max_name_len,
    double* out_tick_size,
    double* out_lot_size,
    double* out_min_notional
);

HFT_EXPORT void*    fast_strategy_prng_create(uint64_t seed);
HFT_EXPORT void     fast_strategy_prng_free(void* handle);
HFT_EXPORT uint32_t fast_strategy_prng_dither_us(void* handle, uint32_t min_us, uint32_t max_us);

// Package 17: Adversarial Microstructure & Smart Order Routing (SOR) Forensics Engine
HFT_EXPORT void*  fast_flicker_filter_create(double min_persist_ms);
HFT_EXPORT void   fast_flicker_filter_free(void* handle);
HFT_EXPORT void   fast_flicker_filter_update(void* handle, int is_bid, double price, double qty, uint64_t timestamp_ns, int is_cancel);
HFT_EXPORT void   fast_flicker_filter_trade(void* handle, int is_bid, double price, double qty);
HFT_EXPORT void   fast_flicker_filter_compute(void* handle, uint64_t current_time_ns, double* out_filtered_obi, double* out_filtered_micro_price, int* out_spoofs_filtered);

HFT_EXPORT double fast_randomize_child_order(double base_qty, double min_pct, double max_pct, double lot_size, uint64_t seed);
HFT_EXPORT double fast_randomize_interval_ms(double base_ms, double jitter_range_ms, uint64_t seed);

HFT_EXPORT void*  fast_basis_guard_create(double max_basis_bps, double max_zscore, size_t window_size);
HFT_EXPORT void   fast_basis_guard_free(void* handle);
HFT_EXPORT void   fast_basis_guard_update(void* handle, double perp_price, double spot_price, uint64_t timestamp_ns);
HFT_EXPORT void   fast_basis_guard_check(void* handle, int* out_is_halted, double* out_basis_bps, double* out_zscore, double* out_mean_basis);

HFT_EXPORT void*  fast_iceberg_detector_create(double threshold_multiplier);
HFT_EXPORT void   fast_iceberg_detector_free(void* handle);
HFT_EXPORT void   fast_iceberg_detector_on_book(void* handle, int is_bid, double price, double visible_qty);
HFT_EXPORT void   fast_iceberg_detector_on_trade(void* handle, int is_bid, double price, double executed_qty);
HFT_EXPORT int    fast_iceberg_detector_check(void* handle, double price, int* out_has_iceberg, double* out_est_hidden_qty);

HFT_EXPORT void*  fast_fee_tier_tracker_create(double warning_buffer_pct);
HFT_EXPORT void   fast_fee_tier_tracker_free(void* handle);
HFT_EXPORT void   fast_fee_tier_tracker_record(void* handle, double trade_usd, uint64_t timestamp_ns);
HFT_EXPORT void   fast_fee_tier_tracker_set_volume(void* handle, double volume_usd);
HFT_EXPORT void   fast_fee_tier_tracker_status(
    void* handle,
    uint64_t current_time_ns,
    int* out_tier,
    double* out_rolling_vol,
    double* out_dist_cliff_pct,
    int* out_is_warning,
    double* out_maker_fee_bps,
    double* out_taker_fee_bps
);

// Package 18: Zero-Trust Enclave Signing & Memory-Protected Key Custody Vault
HFT_EXPORT void* fast_enclave_vault_create();
HFT_EXPORT void  fast_enclave_vault_free(void* handle);
HFT_EXPORT int   fast_enclave_vault_load_direct(void* handle, const char* secret, size_t len);
HFT_EXPORT int   fast_enclave_vault_load_split_shares(void* handle, const char* share_a, const char* share_b, size_t len);
HFT_EXPORT int   fast_enclave_vault_sign(void* handle, const char* payload, size_t payload_len, char* out_hex_sig, size_t max_out_len);
HFT_EXPORT void  fast_enclave_vault_purge(void* handle);
HFT_EXPORT int   fast_enclave_vault_is_active(void* handle);
HFT_EXPORT int   fast_enclave_vault_is_mlocked(void* handle);

// Package 19: Automated Quantitative Governance, CUSUM Drift & Capacity Engine
HFT_EXPORT void*  fast_cusum_drift_create(double target_mean_bps, double min_shift_bps, double warn_thresh, double halt_thresh);
HFT_EXPORT void   fast_cusum_drift_free(void* handle);
HFT_EXPORT int    fast_cusum_drift_update(void* handle, double net_bps_per_trade);
HFT_EXPORT void   fast_cusum_drift_get_status(void* handle, double* out_stat, double* out_multiplier, int* out_state, uint64_t* out_trades, double* out_realized_mean);

HFT_EXPORT double fast_market_impact_bps(double order_qty, double adv_qty, double daily_vol_bps, double eta_constant);
HFT_EXPORT double fast_solve_capacity_ceiling(double gross_alpha_bps, double fee_bps, double min_hurdle_bps, double adv_qty, double daily_vol_bps, double eta_constant);

// Package 20: Institutional Disaster Recovery (DR) & Chaos Resilience Engine
HFT_EXPORT void* fast_oms_freeze_guard_create(uint64_t max_unacked_ns);
HFT_EXPORT void  fast_oms_freeze_guard_free(void* handle);
HFT_EXPORT void  fast_oms_freeze_guard_submit(void* handle, uint64_t timestamp_ns);
HFT_EXPORT void  fast_oms_freeze_guard_ack(void* handle, uint64_t timestamp_ns);
HFT_EXPORT int   fast_oms_freeze_guard_check(void* handle, uint64_t current_ts_ns);
HFT_EXPORT void  fast_oms_freeze_guard_reset(void* handle);

HFT_EXPORT void* fast_dead_mans_switch_create(uint64_t timeout_ns);
HFT_EXPORT void  fast_dead_mans_switch_free(void* handle);
HFT_EXPORT void  fast_dead_mans_switch_heartbeat(void* handle, uint64_t timestamp_ns);
HFT_EXPORT int   fast_dead_mans_switch_check(void* handle, uint64_t current_ts_ns);

HFT_EXPORT void* fast_flash_crash_collar_create(double max_move_pct, double max_spread_bps);
HFT_EXPORT void  fast_flash_crash_collar_free(void* handle);
HFT_EXPORT int   fast_flash_crash_collar_tick(void* handle, double price, double spread_bps, uint64_t timestamp_ns);
HFT_EXPORT void  fast_flash_crash_collar_reset(void* handle);

// Package 21: Formal Concurrency, Memory Model & Memory Arena Exhaustion Engine
HFT_EXPORT void*  fast_formal_spsc_create();
HFT_EXPORT void   fast_formal_spsc_free(void* handle);
HFT_EXPORT int    fast_formal_spsc_push(void* handle, uint64_t val);
HFT_EXPORT int    fast_formal_spsc_pop(void* handle, uint64_t* out_val);
HFT_EXPORT size_t fast_formal_spsc_size(void* handle);

HFT_EXPORT void*  fast_formal_seqlock_create();
HFT_EXPORT void   fast_formal_seqlock_free(void* handle);
HFT_EXPORT void   fast_formal_seqlock_write(void* handle, double p_bid, double p_ask, double q_bid, double q_ask);
HFT_EXPORT int    fast_formal_seqlock_read(void* handle, double* out_bid, double* out_ask, double* out_q_bid, double* out_q_ask);

HFT_EXPORT void*  fast_order_arena_create(int policy);
HFT_EXPORT void   fast_order_arena_free(void* handle);
HFT_EXPORT int    fast_order_arena_allocate(void* handle, uint64_t order_id, double price, double qty, size_t* out_slot);
HFT_EXPORT void   fast_order_arena_deallocate(void* handle, size_t slot);
HFT_EXPORT void   fast_order_arena_stats(void* handle, size_t* out_alloc, size_t* out_cap, uint64_t* out_evict, uint64_t* out_reject, int* out_exhausted);

// Package 22: Hardware Bus, PCIe, NUMA & DRAM Micro-Physics
HFT_EXPORT void*  fast_nt_stream_create();
HFT_EXPORT void   fast_nt_stream_free(void* handle);
HFT_EXPORT void   fast_nt_stream_write(void* handle, uint64_t ts_ns, uint64_t order_id, double price, double qty, uint32_t flags, uint32_t symbol_id);
HFT_EXPORT void   fast_nt_stream_flush(void* handle);
HFT_EXPORT size_t fast_nt_stream_count(void* handle);

HFT_EXPORT void   fast_numa_audit(const char* iface, int cpu_id, int* out_nic_node, int* out_cpu_node, int* out_colocated, int* out_hop_penalty);
HFT_EXPORT void   fast_hardware_jitter_benchmark(size_t samples, uint64_t* out_p50_ns, uint64_t* out_p99_ns, uint64_t* out_p99999_ns, uint64_t* out_max_ns, uint64_t* out_spikes_gt_1us);
HFT_EXPORT void   fast_cache_separation_audit(size_t offset_a, size_t offset_b, int* out_zero_false_sharing, size_t* out_dist);

// Package 23: Wire-Protocol, TLS Record Framing & Socket Mechanics
HFT_EXPORT int    fast_tls_check_frame_fit(size_t payload_len, uint32_t max_send_fragment);
HFT_EXPORT size_t fast_tls_packet_count(size_t payload_len, uint32_t max_send_fragment);
HFT_EXPORT void   fast_ws_mask_avx2(char* payload, size_t len, uint32_t mask_key);
HFT_EXPORT void   fast_ws_mask_scalar(char* payload, size_t len, uint32_t mask_key);
HFT_EXPORT void   fast_ws_mask_benchmark(size_t frame_bytes, size_t iterations, double* out_scalar_gbps, double* out_avx2_gbps, double* out_speedup);
HFT_EXPORT int    fast_socket_tune_hft(int fd, int* out_nodelay, int* out_keepalive, int* out_idle, int* out_intvl, int* out_cnt, int* out_user_timeout, int* out_busy_poll);
HFT_EXPORT void   fast_tcp_sysctl_audit(int* out_slow_start_idle, int* out_keep_time, int* out_keep_intvl, int* out_keep_probes, int* out_compliant);

// Package 24: Quantitative Microstructure & Toxicity Physics
HFT_EXPORT void*  fast_vpin_create(double bucket_vol, double thresh);
HFT_EXPORT void   fast_vpin_free(void* handle);
HFT_EXPORT void   fast_vpin_trade(void* handle, double price, double qty, int side, uint64_t ts_ns);
HFT_EXPORT void   fast_vpin_get(void* handle, double* out_vpin, double* out_autocorr, double* out_widen_factor, int* out_is_toxic);

HFT_EXPORT void*  fast_penny_detector_create(double tick_size, double micro_size_thresh);
HFT_EXPORT void   fast_penny_detector_free(void* handle);
HFT_EXPORT void   fast_penny_detector_set_quote(void* handle, double price, int side);
HFT_EXPORT void   fast_penny_detector_depth(void* handle, double best_price, double best_qty, int side, uint64_t ts_ns, int* out_action, uint32_t* out_count);

HFT_EXPORT void*  fast_contagion_filter_create(double max_move_pct);
HFT_EXPORT void   fast_contagion_filter_free(void* handle);
HFT_EXPORT void   fast_contagion_filter_tick(void* handle, double price, uint64_t ts_ns, int* out_pause_alt, double* out_momentum_pct);

HFT_EXPORT void*  fast_spread_realization_create(double thresh_ratio);
HFT_EXPORT void   fast_spread_realization_free(void* handle);
HFT_EXPORT void   fast_spread_realization_record(void* handle, double fill_p, double mid_send, double bid_send, double ask_send, int side, double* out_eff_spread, double* out_quoted_spread, double* out_ratio, int* out_excessive);
HFT_EXPORT void   fast_spread_realization_stats(void* handle, double* out_rolling_ratio, uint64_t* out_excessive_cnt, int* out_structural_slippage);

// Package 25: Tamper-Evident Audit Storage & Forensics
HFT_EXPORT void*  fast_tamper_wal_create();
HFT_EXPORT void   fast_tamper_wal_free(void* handle);
HFT_EXPORT size_t fast_tamper_wal_append(void* handle, uint32_t event_type, const void* payload, size_t len, uint64_t ts_ns);
HFT_EXPORT int    fast_tamper_wal_verify(void* handle, size_t* out_tampered_seq);
HFT_EXPORT int    fast_tamper_wal_tamper(void* handle, size_t seq_id, uint8_t byte_val);
HFT_EXPORT size_t fast_tamper_wal_count(void* handle);
HFT_EXPORT void   fast_tamper_wal_tip_hash(void* handle, uint8_t out_hash[32]);

// Package 26: Live Game-Day Production Readiness Drills
HFT_EXPORT int   fast_gameday_cold_start_bootstrap(double wallet_usd, double btc_qty, double btc_upnl, size_t orders_cnt, int64_t ptp_offset_ns, double* out_equity, uint64_t* out_duration_us);
HFT_EXPORT int   fast_gameday_killswitch_latency(size_t resting_orders_count, double simulated_rtt_ms, double* out_latency_ms, int* out_colocated_pass, int* out_cloud_pass);
HFT_EXPORT void* fast_gameday_network_drill_create();
HFT_EXPORT void  fast_gameday_network_drill_free(void* handle);
HFT_EXPORT int   fast_gameday_network_drill_record(void* handle, double rtt_ms, int is_dropped, double* out_rtt, double* out_jitter, double* out_loss, int* out_safety_mode);
HFT_EXPORT void* fast_gameday_hot_reload_create(const char* secret_key);
HFT_EXPORT void  fast_gameday_hot_reload_free(void* handle);
HFT_EXPORT int   fast_gameday_hot_reload_publish(void* handle, double spread_thresh_bps, double max_lot, double vpin_thresh, double min_profit_bps, uint64_t new_version);
HFT_EXPORT int   fast_gameday_hot_reload_evaluate(void* handle, double spread_bps, double proposed_lot);

// Package 27: Sub-Microsecond Hardware, PCIe & Silicon Memory Physics
HFT_EXPORT int   fast_silicon_verify_struct_alignment(size_t* out_book_level_size, size_t* out_active_order_size, size_t* out_risk_state_size);
HFT_EXPORT int   fast_silicon_audit_pcie_nic(const char* iface, uint32_t rx_usecs, uint32_t tx_usecs, int adaptive_rx, int adaptive_tx, uint32_t rx_ring, uint32_t tx_ring, int* out_coalesce_compliant, int* out_ring_optimal, double* out_dispatch_delay_us);
HFT_EXPORT int   fast_silicon_profile_ddio_residency(uint32_t rx_descriptors, uint32_t buffer_packet_size, double ddio_budget_mb, double* out_footprint_mb, int* out_overflows, double* out_hit_rate_pct, double* out_dram_penalty_ns);
HFT_EXPORT int   fast_silicon_audit_smt_contention(uint32_t target_core, int* out_smt_active, int* out_sibling_id, int* out_contention_detected, char* out_remediation_buf, size_t buf_len);

// Package 28: C++20/23 Compiler Codegen, UB & Runtime Determinism
HFT_EXPORT int     fast_determinism_parse_wire_header(const uint8_t* raw_bytes, size_t len, uint16_t* out_msg_type, uint16_t* out_body_len, uint32_t* out_seq_num, uint64_t* out_timestamp_ns, uint64_t* out_channel_id);
HFT_EXPORT int     fast_determinism_safe_notional(int64_t price_ticks, int64_t qty_lots, int64_t* out_notional, uint32_t* out_error_code);
HFT_EXPORT int64_t fast_determinism_saturating_notional(int64_t price_ticks, int64_t qty_lots);
HFT_EXPORT int     fast_determinism_execute_order(const uint8_t* wire_buffer, size_t len, uint64_t order_id, int64_t price_ticks, int64_t qty_lots, uint64_t now_ns, uint64_t* out_ack_order_id, int64_t* out_executed_notional, uint64_t* out_ack_timestamp_ns, uint32_t* out_error_code);
HFT_EXPORT int     fast_determinism_verify_compile_time_tables(uint32_t* out_crc32_entry1, int64_t* out_power_10_exp8, char* out_hex_char_10, uint64_t* out_hash_btc_usdt);
HFT_EXPORT int     fast_determinism_safe_double_to_ticks(double val, double scale, int64_t* out_ticks, uint32_t* out_error_code);
HFT_EXPORT int     fast_determinism_read_unaligned_endian(const uint8_t* buf, int is_big_endian, uint64_t* out_val64, uint32_t* out_val32);

// Package 29: Python 3.13 Hybrid Boundary, GIL & Memory Forensics
HFT_EXPORT void*    fast_hybrid_shm_ring_create();
HFT_EXPORT void     fast_hybrid_shm_ring_free(void* handle);
HFT_EXPORT int      fast_hybrid_shm_ring_get_eventfd(void* handle);
HFT_EXPORT int      fast_hybrid_shm_ring_push(void* handle, uint64_t seq, uint64_t ts_ns, uint32_t strat_id, int32_t action, double price, double qty, const char* symbol);
HFT_EXPORT int      fast_hybrid_shm_ring_pop(void* handle, uint64_t* out_seq, uint64_t* out_ts_ns, uint32_t* out_strat_id, int32_t* out_action, double* out_price, double* out_qty, char* out_symbol, size_t sym_len);
HFT_EXPORT uint64_t fast_hybrid_shm_ring_available(void* handle);

HFT_EXPORT void*    fast_hybrid_quarantine_create();
HFT_EXPORT void     fast_hybrid_quarantine_free(void* handle);
HFT_EXPORT int      fast_hybrid_quarantine_register_order(void* handle, uint32_t strategy_id, uint64_t order_id, double price, double qty);
HFT_EXPORT uint64_t fast_hybrid_quarantine_handle_fault(void* handle, uint32_t strategy_id, const char* reason);
HFT_EXPORT int      fast_hybrid_quarantine_is_active(void* handle, uint32_t strategy_id);
HFT_EXPORT uint32_t fast_hybrid_quarantine_get_fault_count(void* handle, uint32_t strategy_id);
HFT_EXPORT uint64_t fast_hybrid_quarantine_get_canceled_count(void* handle, uint32_t strategy_id);
HFT_EXPORT int      fast_hybrid_quarantine_reset(void* handle, uint32_t strategy_id);

HFT_EXPORT int      fast_hybrid_memory_forensics(int* out_mimalloc, int* out_jemalloc, uint64_t* out_rss_bytes, uint64_t* out_vms_bytes, double* out_fragmentation_ratio, char* out_allocator_name, size_t name_len);

// Package 30: Multi-Venue Clearing, Settlement & Collateral Atomicity
HFT_EXPORT int   fast_collateral_legging_guard_eval(uint64_t intent_id, uint32_t strategy_id, int32_t leg_a_side, double target_qty, double leg_a_filled_qty, double leg_a_fill_price, uint64_t leg_a_fill_ts_ns, int leg_b_rejected, double leg_b_filled_qty, double scratch_market_price, uint64_t now_ns, int* out_scratch_triggered, double* out_scratched_qty, double* out_scratch_price, uint64_t* out_scratch_latency_us);
HFT_EXPORT int   fast_collateral_evaluate_margin(int32_t position_side, double entry_price, double position_qty, double mark_price, double wallet_balance, double mmr, double* out_est_liq_price, double* out_distance_pct, double* out_margin_ratio, int* out_safety_breached, double* out_derisk_qty, int32_t* out_reduce_action);
HFT_EXPORT void* fast_collateral_carry_engine_create();
HFT_EXPORT void  fast_collateral_carry_engine_free(void* handle);
HFT_EXPORT void  fast_collateral_carry_engine_accrue_funding(void* handle, double qty, double mark_price, double funding_rate);
HFT_EXPORT void  fast_collateral_carry_engine_accrue_borrow(void* handle, double borrowed_usd, double hourly_rate, double elapsed_hours);
HFT_EXPORT void  fast_collateral_carry_engine_record_fees(void* handle, double fee_usd);
HFT_EXPORT void  fast_collateral_carry_engine_get_pnl(void* handle, double gross_pnl, double* out_fees, double* out_funding, double* out_borrow, double* out_total_carry, double* out_net_pnl);
HFT_EXPORT void* fast_collateral_wallet_guard_create(double initial_capital);
HFT_EXPORT void  fast_collateral_wallet_guard_free(void* handle);
HFT_EXPORT void  fast_collateral_wallet_guard_transfer(void* handle, double amount, int is_deposit);
HFT_EXPORT void  fast_collateral_wallet_guard_record_pnl(void* handle, double realized_delta, double unrealized_delta);
HFT_EXPORT void  fast_collateral_wallet_guard_get_audit(void* handle, double* out_balance, double* out_deposits, double* out_withdrawals, double* out_adj_peak, double* out_pure_pnl, double* out_drawdown_pct);

// Package 31: Quantitative Signal Integrity & Adversarial Robustness
HFT_EXPORT void* fast_signal_pipeline_create(uint64_t window_ns);
HFT_EXPORT void  fast_signal_pipeline_free(void* handle);
HFT_EXPORT int   fast_signal_pipeline_ingest(void* handle, uint64_t exchange_ts_ns, uint64_t recv_tsc_ns, double price, double qty, int32_t side);
HFT_EXPORT int   fast_signal_pipeline_audit_event(void* handle, uint64_t event_exchange_ts_ns, uint64_t event_recv_tsc_ns, uint64_t query_local_recv_ns, int* out_status);
HFT_EXPORT int   fast_signal_pipeline_compute(void* handle, uint64_t query_local_recv_ns, double* out_vwap, double* out_cvd, double* out_total_volume, size_t* out_sample_count);

HFT_EXPORT void* fast_regime_engine_create(double initial_tick_size, double initial_step_size, double ewma_alpha);
HFT_EXPORT void  fast_regime_engine_free(void* handle);
HFT_EXPORT int   fast_regime_engine_update_tick_size(void* handle, double new_tick_size, double new_step_size);
HFT_EXPORT int   fast_regime_engine_record_trade(void* handle, double fill_qty);
HFT_EXPORT int   fast_regime_engine_evaluate(void* handle, double best_bid, double best_ask, double bid_qty, double ask_qty, double* out_spread_bps, double* out_rel_tick_bps, double* out_depth_ratio, double* out_eff_spread_cost, uint32_t* out_version);

HFT_EXPORT void* fast_adversarial_filter_create(double outlier_band_bps, uint64_t wash_window_ns);
HFT_EXPORT void  fast_adversarial_filter_free(void* handle);
HFT_EXPORT int   fast_adversarial_filter_update_bbo(void* handle, double best_bid, double best_ask);
HFT_EXPORT int   fast_adversarial_filter_ingest_trade(void* handle, uint64_t trade_id, double price, double qty, int32_t side, uint64_t ts_ns, int* out_result);
HFT_EXPORT int   fast_adversarial_filter_eval_cancel(void* handle, uint64_t insert_ts_ns, uint64_t cancel_ts_ns, double fill_qty, int* out_result);
HFT_EXPORT int   fast_adversarial_filter_get_metrics(void* handle, double* out_clean_vol_bps, size_t* out_clean_trades, size_t* out_filtered_outliers, size_t* out_filtered_washes, size_t* out_filtered_spoofs);

HFT_EXPORT int   fast_perturbation_audit(double entry_z_score, double hold_timeout_sec, double obi_threshold, double perturbation_range, double baseline_sharpe, double* out_min_sharpe, double* out_max_sharpe, double* out_mean_sharpe, double* out_degradation_pct, int* out_is_robust, size_t* out_scenarios_tested);

// Package 33: Kernel-Bypass Networking, NIC Firmware & Wire-Level Physics
HFT_EXPORT void* fast_dma_pool_create();
HFT_EXPORT void  fast_dma_pool_free(void* handle);
HFT_EXPORT int   fast_dma_pool_verify_alignment(void* handle, size_t* out_misaligned_idx);
HFT_EXPORT int   fast_dma_pool_ingest_rx(void* handle, const uint8_t* wire_data, size_t len, uint64_t hw_ts_ns, uint32_t* out_buf_id);
HFT_EXPORT int   fast_ethtool_audit(const char* ethtool_text, int* out_lro_disabled, int* out_gro_disabled, int* out_rx_csum, int* out_tx_csum, int* out_tso_disabled, int* out_gso_disabled, int* out_is_compliant, double* out_jitter_us);
HFT_EXPORT int   fast_optical_budget_calculate(double fiber_meters, int is_cut_through, uint32_t switch_hops, uint32_t transceiver_pairs, double* out_fiber_delay_ns, double* out_switch_delay_ns, double* out_phy_delay_ns, double* out_total_wire_ns, double* out_total_wire_us, double* out_sf_penalty_ns);
HFT_EXPORT int   fast_pcie_aspm_audit(const char* lspci_text, int* out_aspm_disabled, int* out_l0s_active, int* out_l1_active, int* out_l1_substates_active, double* out_wakeup_penalty_us, int* out_is_compliant);

// Package 34: Bare-Metal Firmware, BIOS & Silicon Determinism
HFT_EXPORT int   fast_smi_audit(
    const char* hwlat_log,
    uint64_t msr_smi_delta,
    double duration_hours,
    double latency_threshold_us,
    int* out_is_compliant,
    uint64_t* out_total_smi,
    uint64_t* out_spikes_detected,
    double* out_max_latency_us,
    int* out_usb_legacy_disabled,
    int* out_thermal_smi_disabled,
    int* out_c_states_disabled,
    char* out_diagnostic,
    size_t max_diag_len
);

HFT_EXPORT int   fast_dram_interleaving_audit(
    const char* dmidecode_output,
    uint32_t expected_channels,
    int* out_is_compliant,
    uint32_t* out_channels_populated,
    uint32_t* out_dimms_installed,
    int* out_cap_uniform,
    int* out_speed_uniform,
    int* out_rank_uniform,
    uint32_t* out_configured_speed,
    double* out_peak_bw_gb_s,
    double* out_asymmetric_penalty_ns,
    char* out_diagnostic,
    size_t max_diag_len
);

HFT_EXPORT int   fast_cpu_barriers_benchmark(
    size_t iterations,
    double* out_rdtsc_cycles,
    double* out_pause_cycles,
    double* out_lfence_cycles,
    double* out_mfence_cycles,
    double* out_spin_watts_no_pause,
    double* out_spin_watts_with_pause,
    int* out_is_compliant,
    char* out_diagnostic,
    size_t max_diag_len
);

HFT_EXPORT void* fast_watchdog_create(uint32_t timeout_sec, double cod_latency_ms);
HFT_EXPORT void  fast_watchdog_free(void* handle);
HFT_EXPORT void  fast_watchdog_arm(void* handle);
HFT_EXPORT void  fast_watchdog_disarm(void* handle);
HFT_EXPORT int   fast_watchdog_ping(void* handle);
HFT_EXPORT void  fast_watchdog_advance(void* handle, uint32_t elapsed_sec);
HFT_EXPORT void  fast_watchdog_freeze(void* handle);
HFT_EXPORT int   fast_watchdog_get_status(
    void* handle,
    int* out_is_armed,
    uint32_t* out_timeout_sec,
    uint32_t* out_remaining_sec,
    int* out_bmc_alert_enabled,
    int* out_dead_man_swept,
    double* out_cod_latency_ms,
    char* out_last_status,
    size_t max_status_len,
    char* out_diagnostic,
    size_t max_diag_len
);

// Package 35: Supply-Chain Provenance, Build Reproducibility & Cryptographic Attestation
HFT_EXPORT int fast_audit_reproducible_build(
    const char* build1_sha256,
    const char* build2_sha256,
    uint64_t source_date_epoch,
    const char* compiler_flags,
    int* out_is_reproducible,
    int* out_digests_match,
    int* out_epoch_set,
    int* out_pfx_map,
    int* out_rnd_seed,
    int* out_date_time,
    char* out_diagnostic,
    size_t max_diag_len
);

HFT_EXPORT int fast_audit_sbom(
    const char* manifest_json,
    int* out_is_compliant,
    uint32_t* out_total_audited,
    uint32_t* out_pinned,
    uint32_t* out_unpinned,
    uint32_t* out_tampered,
    char* out_diagnostic,
    size_t max_diag_len
);

HFT_EXPORT void*  fast_secret_vault_create();
HFT_EXPORT void   fast_secret_vault_free(void* handle);
HFT_EXPORT int    fast_secret_vault_inject(void* handle, const char* secret_data, size_t secret_len, const char* env_var_to_scrub);
HFT_EXPORT size_t fast_secret_vault_read(void* handle, char* out_buf, size_t max_buf_len);
HFT_EXPORT int    fast_secret_vault_get_status(
    void* handle,
    int* out_memfd,
    int* out_is_sealed,
    uint32_t* out_seals_mask,
    size_t* out_size_bytes,
    int* out_env_scrubbed,
    char* out_diagnostic,
    size_t max_diag_len
);

HFT_EXPORT int fast_binary_integrity_verify(
    const char* binary_path,
    const char* signature_path,
    const char* pubkey_pem_path,
    int* out_is_verified,
    uint32_t* out_size_bytes,
    char* out_binary_sha256,
    size_t max_sha_len,
    char* out_sig_hex,
    size_t max_sig_len,
    char* out_diagnostic,
    size_t max_diag_len
);

// Package 36: Market-Manipulation Surveillance & Exchange Compliance Guards
HFT_EXPORT void*  fast_anti_spoofing_create();
HFT_EXPORT void   fast_anti_spoofing_free(void* handle);
HFT_EXPORT void   fast_anti_spoofing_record_placement(
    void* handle, uint64_t order_id, uint32_t strategy_id, int32_t side,
    double price, double quantity, double best_bid, double best_ask, double tick_size, uint64_t placed_ts_ns
);
HFT_EXPORT void   fast_anti_spoofing_record_fill(void* handle, uint64_t order_id, int32_t side, uint64_t fill_ts_ns);
HFT_EXPORT int    fast_anti_spoofing_evaluate_cancel(
    void* handle, uint64_t order_id, uint64_t cancel_ts_ns,
    int* out_is_violation, double* out_latency_after_fill_ms, char* out_reason, size_t max_reason_len
);
HFT_EXPORT int    fast_anti_spoofing_get_report(
    void* handle, int* out_is_compliant, uint64_t* out_total_orders,
    uint64_t* out_non_bbo_placed, uint64_t* out_non_bbo_canceled, uint64_t* out_non_bbo_filled,
    double* out_otr, uint32_t* out_spoofing_count, char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT void*  fast_quote_stuffing_create(double min_lifetime_ms);
HFT_EXPORT void   fast_quote_stuffing_free(void* handle);
HFT_EXPORT void   fast_quote_stuffing_register_quote(
    void* handle, uint64_t order_id, uint32_t strategy_id, int32_t side, double price, uint64_t insert_ts_ns
);
HFT_EXPORT int    fast_quote_stuffing_evaluate_cancel(
    void* handle, uint64_t order_id, uint64_t cancel_req_ts_ns, double current_mid,
    int is_emergency_kill_switch, int* out_permitted, char* out_reason, size_t max_reason_len
);
HFT_EXPORT int    fast_quote_stuffing_get_report(
    void* handle, int* out_is_compliant, uint64_t* out_total_cancels,
    uint64_t* out_compliant, uint64_t* out_adverse_exempt, uint64_t* out_emergency_exempt,
    uint64_t* out_blocked, double* out_min_lifetime, char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT void*  fast_stp_guard_create(uint32_t master_group_id, uint32_t mode);
HFT_EXPORT void   fast_stp_guard_free(void* handle);
HFT_EXPORT void   fast_stp_guard_register_resting(
    void* handle, uint64_t order_id, const char* sub_account, uint32_t stp_group_id, int32_t side, double price, double quantity
);
HFT_EXPORT void   fast_stp_guard_remove_resting(void* handle, uint64_t order_id);
HFT_EXPORT int    fast_stp_guard_screen_order(
    void* handle, uint64_t incoming_order_id, const char* incoming_sub_account, uint32_t stp_group_id,
    int32_t incoming_side, double incoming_price, double incoming_qty, int* out_safe_to_route,
    uint64_t* out_conflicting_order_id, char* out_action, size_t max_action_len
);
HFT_EXPORT int    fast_stp_guard_get_report(
    void* handle, int* out_is_compliant, uint64_t* out_total_checked,
    uint64_t* out_intercepted, uint64_t* out_public_wash, char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT int fast_wash_trade_audit(
    const uint64_t* trade_ids, const uint32_t* strat_ids, const int32_t* sides,
    const double* prices, const double* qtys, const uint64_t* timestamps_ns,
    const char** symbols, size_t count, uint64_t window_ns,
    int* out_is_compliant, uint64_t* out_roundtrips, double* out_wash_vol_usd,
    char* out_diagnostic, size_t max_diag_len
);

// Package 37: Advanced Quantitative Attribution & Stochastic Stress Testing
HFT_EXPORT int fast_pnl_waterfall_decompose(
    const uint64_t* trade_ids, const int32_t* sides, const int32_t* is_makers,
    const double* prices, const double* qtys, const double* arrival_mids,
    const double* exit_mids, const double* fees, size_t count, double total_funding_usd,
    double* out_alpha, double* out_spread_capture, double* out_slippage,
    double* out_fees, double* out_funding, double* out_net_pnl, double* out_discrepancy,
    char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT void* fast_counterfactual_logger_create();
HFT_EXPORT void  fast_counterfactual_logger_free(void* handle);
HFT_EXPORT void  fast_counterfactual_record_event(
    void* handle, uint64_t event_id, uint32_t strategy_id, int32_t side,
    double rejected_price, double quantity, uint64_t rejection_ts_ns,
    double mid_5s_later, const char* reason
);
HFT_EXPORT int   fast_counterfactual_get_summary(
    void* handle, uint64_t* out_total, uint64_t* out_toxic_avoided,
    uint64_t* out_profitable_choked, double* out_losses_avoided,
    double* out_profits_choked, double* out_net_benefit,
    char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT int fast_copula_tail_stress_simulate(
    const double* returns_flat, size_t num_assets, size_t num_obs,
    double gross_notional_usd, double lower_quantile,
    double* out_pearson_avg, double* out_lambda_l, double* out_crash_rho,
    double* out_normal_var, double* out_tail_cvar, double* out_haircut_mult,
    char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT int fast_deflated_sharpe_compute(
    double observed_sharpe, uint32_t num_trials, uint32_t num_obs,
    double skewness, double kurtosis,
    double* out_expected_max_null, double* out_se, double* out_dsr,
    int* out_is_significant, char* out_diagnostic, size_t max_diag_len
);

// Package 38: Enterprise SRE Command Center, Out-of-Band Kill & Forensic Export
HFT_EXPORT int fast_slo_evaluate(
    const char* sli_name, double target_slo_pct,
    uint64_t total_events, uint64_t bad_events,
    uint64_t events_1h, uint64_t bad_1h,
    uint64_t events_6h, uint64_t bad_6h,
    double* out_observed_pct, double* out_remaining_budget_pct,
    double* out_burn_1h, double* out_burn_6h, double* out_burn_3d,
    double* out_tte_hours, int* out_alert_level,
    char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT int fast_oob_verify_token(
    const char* psk_secret, const char* incoming_token,
    uint64_t request_ts_ns, uint64_t current_ts_ns,
    const char* venue, const char* action,
    int* out_is_auth, int* out_is_replay,
    char* out_diagnostic, size_t max_diag_len
);

// Section 7: Master Institutional Sign-Off Checklist Auditor
HFT_EXPORT int fast_master_institutional_signoff_audit(
    int* out_total_layers, int* out_passed_layers, int* out_failed_layers,
    double* out_compliance_pct, int* out_is_certified,
    char* out_diagnostic, size_t max_diag_len
);

// Package 31: Exchange Protocol, HTTP/2 & WebSocket Edge-Case Defense Engine
HFT_EXPORT void* fast_ws_defragmenter_create();
HFT_EXPORT void  fast_ws_defragmenter_free(void* handle);
HFT_EXPORT int   fast_ws_defragment_ingest(
    void* handle, int fin, uint8_t opcode, const uint8_t* payload, size_t len, int rsv1_deflate,
    int* out_complete, uint8_t* out_opcode, size_t* out_total_bytes, int* out_deflate,
    const uint8_t** out_payload_ptr
);
HFT_EXPORT int   fast_ws_decompress_deflate(
    const uint8_t* compressed, size_t len, uint8_t* out_buf, size_t max_len, size_t* out_written
);
HFT_EXPORT int   fast_http2_process_goaway(
    uint32_t last_stream_id, uint32_t error_code, int is_conn_close, uint32_t query_stream_id, int is_idempotent,
    int* out_state, int* out_open_fresh, int* out_can_retry, char* out_diag, size_t max_diag_len
);
HFT_EXPORT int   fast_ratelimit_parse_headers(
    const char* headers, int status_code, uint32_t limit_weight, uint32_t limit_orders_10s,
    uint32_t* out_used_weight, double* out_weight_pct, uint32_t* out_orders_10s, double* out_orders_pct,
    uint32_t* out_retry_after, int* out_is_throttled, double* out_delay_ms, char* out_diag, size_t max_diag_len
);
HFT_EXPORT int   fast_numeric_format_aligned(
    double value, double step_size, char* out_buf, size_t max_buf_len, int* out_success
);
HFT_EXPORT int   fast_order_reject_classify(
    int32_t error_code, const char* error_msg,
    int* out_action, int* out_trip_hard_kill, int* out_query_by_id, int* out_update_inv_only,
    char* out_action_name, size_t max_name_len, char* out_diag, size_t max_diag_len
);

// Package 39: Multi-Symbol Portfolio, Margin & PnL Accounting Engine
HFT_EXPORT void* fast_portfolio_gate_create(double account_equity, double max_portfolio_leverage);
HFT_EXPORT void  fast_portfolio_gate_free(void* handle);
HFT_EXPORT void  fast_portfolio_gate_set_bucket_cap(void* handle, uint32_t bucket_id, double max_bucket_leverage);
HFT_EXPORT int   fast_portfolio_gate_register_symbol(
    void* handle, const char* symbol, uint32_t bucket_id, double position_qty, double mark_price
);
HFT_EXPORT int   fast_portfolio_gate_evaluate_order(
    void* handle, const char* symbol, int32_t side, double order_qty, double order_price,
    int* out_is_approved, int* out_reject_code,
    double* out_proposed_total_notional, double* out_max_total_notional,
    double* out_proposed_bucket_notional, double* out_max_bucket_notional,
    double* out_max_allowed_qty, char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT int   fast_perpetual_mark_risk_evaluate(
    int32_t position_side, double entry_price, double position_qty,
    double mark_price, double last_price, double wallet_balance,
    double mmr, double max_divergence_threshold_bps,
    int* out_action, double* out_p_liq, double* out_dist_mark_pct, double* out_dist_ltp_pct,
    double* out_upnl_mark, double* out_upnl_ltp, double* out_margin_ratio_mark, double* out_margin_ratio_ltp,
    int* out_outlier_detected, int* out_panic_suppressed, char* out_diagnostic, size_t max_diag_len
);

HFT_EXPORT void* fast_position_vwap_ledger_create(double lot_size);
HFT_EXPORT void  fast_position_vwap_ledger_free(void* handle);
HFT_EXPORT void  fast_position_vwap_ledger_reset(void* handle);
HFT_EXPORT int   fast_position_vwap_ledger_record_fill(
    void* handle, int32_t fill_side, double fill_qty, double fill_price,
    double fee_rate, int is_maker, uint64_t timestamp_ns, int* out_success
);
HFT_EXPORT int   fast_position_vwap_ledger_get_state(
    void* handle, double* out_net_qty, int64_t* out_net_lots, double* out_avg_entry_price,
    double* out_gross_notional, double* out_realized_pnl, double* out_total_fees,
    double* out_net_realized_pnl, uint32_t* out_fill_count, uint64_t* out_open_ts_ns,
    uint64_t* out_hold_duration_ns, int* out_is_flat, char* out_diagnostic, size_t max_diag_len
);
HFT_EXPORT void  fast_position_vwap_ledger_reset_if_flat(void* handle);

#endif // TANGO_FAST_HFT_CORE_H
