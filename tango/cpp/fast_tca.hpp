/**
 * TANGO HFT INSTITUTIONAL TRANSACTION COST ANALYSIS (TCA) & MARKOUT ENGINE
 * Ultra-Low Latency C++20 Header.
 *
 * Implements:
 * 1. Implementation Shortfall (Arrival Price Slippage in bps) decomposed into:
 *    - Alpha Delay Drift (decision/arrival to exchange receipt)
 *    - Market Impact / Crossing Spread (exchange receipt to fill)
 * 2. Queue Position & Fill-Rate Decay for Passive Maker Orders:
 *    - Exact time-in-book until fill vs cancel
 *    - Fill ratio segmented by queue depth (< 5 BTC, 5-20 BTC, 20-50 BTC, > 50 BTC)
 * 3. Multi-Horizon Post-Trade Markout Curves (10ms, 50ms, 100ms, 500ms, 1s, 5s, 30s):
 *    - Segmented by: Maker vs Taker, Volatility Regime, Tick-to-Trade Latency Deciles
 *    - Empirical detection of adverse selection on passive quotes
 * 4. Inventory Half-Life & Progressive Time-Decay Liquidation Engine:
 *    - p50 and p95 holding duration telemetry
 *    - Exponential tightening of exit price toward mid-market as holding time decays
 *    - Emergency time-decay market sweep after 45 seconds to purge toxic inventory
 */

#pragma once

#include <cstdint>
#include <cmath>
#include <vector>
#include <array>
#include <string>
#include <algorithm>
#include <mutex>
#include <limits>
#include <numeric>

namespace tango {
namespace hft {

constexpr size_t NUM_MARKOUT_HORIZONS = 7;
constexpr std::array<uint64_t, NUM_MARKOUT_HORIZONS> MARKOUT_HORIZONS_MS = {
    10, 50, 100, 500, 1000, 5000, 30000
};

enum class VolatilityRegime : uint8_t {
    LOW = 0,
    NORMAL = 1,
    HIGH = 2,
    SPIKE = 3
};

enum class QueueDepthBucket : uint8_t {
    SHALLOW_LT_5_BTC = 0,   // < 5 BTC
    MEDIUM_5_TO_20_BTC = 1, // 5 to 20 BTC
    DEEP_20_TO_50_BTC = 2,  // 20 to 50 BTC
    WALL_GT_50_BTC = 3,     // > 50 BTC
    COUNT = 4
};

struct alignas(64) ImplementationShortfall {
    double total_shortfall_bps;
    double delay_drift_bps;
    double execution_impact_bps;
    bool is_price_improved;

    static ImplementationShortfall calculate(
        double execution_price,
        double arrival_mid_price,
        double exchange_recv_mid_price,
        int32_t side // +1 for BUY, -1 for SELL
    ) noexcept {
        if (arrival_mid_price <= 0.0 || execution_price <= 0.0) {
            return {0.0, 0.0, 0.0, false};
        }
        const double dir = (side > 0) ? 1.0 : -1.0;
        
        // Total shortfall in bps: ((exec_price - arrival_mid) / arrival_mid) * 10,000 * side
        const double total = ((execution_price - arrival_mid_price) / arrival_mid_price) * 10000.0 * dir;
        
        // Delay drift in bps: ((exchange_recv - arrival_mid) / arrival_mid) * 10,000 * side
        double delay = 0.0;
        if (exchange_recv_mid_price > 0.0) {
            delay = ((exchange_recv_mid_price - arrival_mid_price) / arrival_mid_price) * 10000.0 * dir;
        }
        
        // Market impact / crossing spread = total - delay
        const double impact = total - delay;
        const bool price_improved = (total < 0.0);

        return {total, delay, impact, price_improved};
    }
};

struct alignas(64) TcaFillRecord {
    uint64_t fill_id;
    uint64_t trace_id;
    uint32_t symbol_id;
    int32_t side; // +1 Buy, -1 Sell
    bool is_maker;
    double fill_price;
    double fill_qty;
    uint64_t fill_timestamp_ns;
    uint64_t tick_to_trade_latency_ns;
    VolatilityRegime vol_regime;
    double arrival_mid_price;
    double exchange_recv_mid_price;
    
    // Markouts at 10ms, 50ms, 100ms, 500ms, 1s, 5s, 30s
    std::array<double, NUM_MARKOUT_HORIZONS> markout_bps;
    std::array<bool, NUM_MARKOUT_HORIZONS> markout_recorded;

    TcaFillRecord() {
        fill_id = 0;
        trace_id = 0;
        symbol_id = 0;
        side = 1;
        is_maker = true;
        fill_price = 0.0;
        fill_qty = 0.0;
        fill_timestamp_ns = 0;
        tick_to_trade_latency_ns = 0;
        vol_regime = VolatilityRegime::NORMAL;
        arrival_mid_price = 0.0;
        exchange_recv_mid_price = 0.0;
        for (size_t i = 0; i < NUM_MARKOUT_HORIZONS; ++i) {
            markout_bps[i] = 0.0;
            markout_recorded[i] = false;
        }
    }
};

struct QueueDepthRecord {
    uint64_t order_id;
    uint64_t placement_ns;
    uint64_t terminal_ns;
    double queue_depth_ahead;
    QueueDepthBucket bucket;
    bool is_filled; // true = filled, false = cancelled
};

struct QueueBucketSummary {
    uint32_t total_orders;
    uint32_t filled_orders;
    uint32_t cancelled_orders;
    double fill_rate;
    double avg_time_in_book_ms;
    double p50_time_to_fill_ms;
    double p95_time_to_fill_ms;
};

struct MarkoutHorizonSummary {
    uint64_t horizon_ms;
    double avg_markout_bps;
    double toxic_adverse_ratio; // fraction of fills where markout < 0.0
    uint32_t sample_count;
};

class InstitutionalTcaEngine {
private:
    mutable std::mutex mutex_;
    std::vector<TcaFillRecord> fills_;
    std::vector<QueueDepthRecord> queue_orders_;

    static QueueDepthBucket classify_depth(double depth_btc) noexcept {
        if (depth_btc < 5.0) return QueueDepthBucket::SHALLOW_LT_5_BTC;
        if (depth_btc <= 20.0) return QueueDepthBucket::MEDIUM_5_TO_20_BTC;
        if (depth_btc <= 50.0) return QueueDepthBucket::DEEP_20_TO_50_BTC;
        return QueueDepthBucket::WALL_GT_50_BTC;
    }

public:
    InstitutionalTcaEngine() {
        fills_.reserve(8192);
        queue_orders_.reserve(8192);
    }

    // Record an execution fill
    void record_fill(
        uint64_t fill_id,
        uint64_t trace_id,
        uint32_t symbol_id,
        int32_t side,
        bool is_maker,
        double fill_price,
        double fill_qty,
        uint64_t fill_timestamp_ns,
        uint64_t tick_to_trade_latency_ns,
        uint8_t vol_regime_int,
        double arrival_mid_price,
        double exchange_recv_mid_price
    ) {
        std::lock_guard<std::mutex> lock(mutex_);
        TcaFillRecord rec;
        rec.fill_id = fill_id;
        rec.trace_id = trace_id;
        rec.symbol_id = symbol_id;
        rec.side = side;
        rec.is_maker = is_maker;
        rec.fill_price = fill_price;
        rec.fill_qty = fill_qty;
        rec.fill_timestamp_ns = fill_timestamp_ns;
        rec.tick_to_trade_latency_ns = tick_to_trade_latency_ns;
        rec.vol_regime = static_cast<VolatilityRegime>(std::min<uint8_t>(vol_regime_int, 3));
        rec.arrival_mid_price = arrival_mid_price;
        rec.exchange_recv_mid_price = exchange_recv_mid_price;

        fills_.push_back(rec);
    }

    // Record passive order lifecycle for queue position & fill rate decay
    void record_passive_order_lifecycle(
        uint64_t order_id,
        uint64_t placement_ns,
        uint64_t terminal_ns,
        double queue_depth_ahead_btc,
        bool is_filled
    ) {
        std::lock_guard<std::mutex> lock(mutex_);
        QueueDepthRecord rec;
        rec.order_id = order_id;
        rec.placement_ns = placement_ns;
        rec.terminal_ns = terminal_ns;
        rec.queue_depth_ahead = queue_depth_ahead_btc;
        rec.bucket = classify_depth(queue_depth_ahead_btc);
        rec.is_filled = is_filled;
        queue_orders_.push_back(rec);
    }

    // Evaluate markouts on incoming mid-price updates
    void update_mid_price(uint32_t symbol_id, double current_mid, uint64_t current_timestamp_ns) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (current_mid <= 0.0) return;

        for (auto& fill : fills_) {
            if (fill.symbol_id != symbol_id) continue;
            if (current_timestamp_ns < fill.fill_timestamp_ns) continue;

            const uint64_t elapsed_ms = (current_timestamp_ns - fill.fill_timestamp_ns) / 1'000'000ULL;
            const double dir = (fill.side > 0) ? 1.0 : -1.0;

            for (size_t h = 0; h < NUM_MARKOUT_HORIZONS; ++h) {
                if (!fill.markout_recorded[h] && elapsed_ms >= MARKOUT_HORIZONS_MS[h]) {
                    // Markout in bps: ((current_mid - fill_price) / fill_price) * 10,000 * side
                    double markout = ((current_mid - fill.fill_price) / fill.fill_price) * 10000.0 * dir;
                    fill.markout_bps[h] = markout;
                    fill.markout_recorded[h] = true;
                }
            }
        }
    }

    // Compute segmented markout curves
    std::array<MarkoutHorizonSummary, NUM_MARKOUT_HORIZONS> get_markout_curve_segmented(
        int filter_maker_only, // 1 = maker, 0 = taker, -1 = all
        int filter_vol_regime, // 0..3, or -1 for all
        int latency_decile_filter // 1..10, or -1 for all
    ) const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::array<MarkoutHorizonSummary, NUM_MARKOUT_HORIZONS> summaries{};

        // Determine latency threshold if filtering by decile
        uint64_t min_lat = 0;
        uint64_t max_lat = std::numeric_limits<uint64_t>::max();
        if (latency_decile_filter >= 1 && latency_decile_filter <= 10 && !fills_.empty()) {
            std::vector<uint64_t> lats;
            lats.reserve(fills_.size());
            for (const auto& f : fills_) {
                lats.push_back(f.tick_to_trade_latency_ns);
            }
            std::sort(lats.begin(), lats.end());
            size_t n = lats.size();
            size_t low_idx = ((latency_decile_filter - 1) * n) / 10;
            size_t high_idx = (latency_decile_filter * n) / 10;
            if (high_idx >= n) high_idx = n - 1;
            min_lat = lats[low_idx];
            max_lat = lats[high_idx];
        }

        for (size_t h = 0; h < NUM_MARKOUT_HORIZONS; ++h) {
            summaries[h].horizon_ms = MARKOUT_HORIZONS_MS[h];
            double sum_bps = 0.0;
            uint32_t count = 0;
            uint32_t toxic_count = 0;

            for (const auto& fill : fills_) {
                // Apply maker/taker filter
                if (filter_maker_only == 1 && !fill.is_maker) continue;
                if (filter_maker_only == 0 && fill.is_maker) continue;

                // Apply volatility regime filter
                if (filter_vol_regime >= 0 && static_cast<int>(fill.vol_regime) != filter_vol_regime) continue;

                // Apply latency filter
                if (latency_decile_filter >= 1 && latency_decile_filter <= 10) {
                    if (fill.tick_to_trade_latency_ns < min_lat || fill.tick_to_trade_latency_ns > max_lat) continue;
                }

                if (fill.markout_recorded[h]) {
                    const double bps = fill.markout_bps[h];
                    sum_bps += bps;
                    count++;
                    if (bps < 0.0) {
                        toxic_count++;
                    }
                }
            }

            summaries[h].sample_count = count;
            summaries[h].avg_markout_bps = (count > 0) ? (sum_bps / count) : 0.0;
            summaries[h].toxic_adverse_ratio = (count > 0) ? (static_cast<double>(toxic_count) / count) : 0.0;
        }

        return summaries;
    }

    // Compute queue depth fill rate decay statistics
    std::array<QueueBucketSummary, static_cast<size_t>(QueueDepthBucket::COUNT)> get_queue_depth_statistics() const {
        std::lock_guard<std::mutex> lock(mutex_);
        std::array<QueueBucketSummary, static_cast<size_t>(QueueDepthBucket::COUNT)> stats{};

        std::array<std::vector<double>, static_cast<size_t>(QueueDepthBucket::COUNT)> fill_times_ms;

        for (const auto& q : queue_orders_) {
            size_t b = static_cast<size_t>(q.bucket);
            if (b >= static_cast<size_t>(QueueDepthBucket::COUNT)) continue;

            stats[b].total_orders++;
            double time_ms = (q.terminal_ns > q.placement_ns) ? 
                             static_cast<double>(q.terminal_ns - q.placement_ns) / 1'000'000.0 : 0.0;

            if (q.is_filled) {
                stats[b].filled_orders++;
                fill_times_ms[b].push_back(time_ms);
            } else {
                stats[b].cancelled_orders++;
            }
        }

        for (size_t b = 0; b < static_cast<size_t>(QueueDepthBucket::COUNT); ++b) {
            if (stats[b].total_orders > 0) {
                stats[b].fill_rate = static_cast<double>(stats[b].filled_orders) / stats[b].total_orders;
            }
            if (!fill_times_ms[b].empty()) {
                double sum = std::accumulate(fill_times_ms[b].begin(), fill_times_ms[b].end(), 0.0);
                stats[b].avg_time_in_book_ms = sum / fill_times_ms[b].size();

                std::sort(fill_times_ms[b].begin(), fill_times_ms[b].end());
                size_t n = fill_times_ms[b].size();
                size_t p50_idx = n / 2;
                size_t p95_idx = static_cast<size_t>(n * 0.95);
                if (p95_idx >= n) p95_idx = n - 1;
                stats[b].p50_time_to_fill_ms = fill_times_ms[b][p50_idx];
                stats[b].p95_time_to_fill_ms = fill_times_ms[b][p95_idx];
            }
        }

        return stats;
    }

    size_t total_fills() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return fills_.size();
    }
};

/**
 * INVENTORY AGING & PROGRESSIVE TIME-DECAY EXIT ENGINE
 * Tracks inventory holding durations (p50 and p95) and implements progressive
 * time-decay exit price tightening towards mid-market to prevent toxic inventory accumulation.
 */
class InventoryAgingEngine {
private:
    mutable std::mutex mutex_;
    std::vector<double> closed_holding_durations_sec_;
    double intended_holding_sec_{3.0};       // Default intended scalp duration: 3 seconds
    double progressive_decay_start_sec_{15.0}; // Begin tightening exit price after 15 seconds
    double emergency_timeout_sec_{45.0};      // Hard liquidation cutoff: 45 seconds
    double half_life_sec_{20.0};             // Exponential decay half-life

public:
    InventoryAgingEngine(
        double intended_sec = 3.0,
        double decay_start_sec = 15.0,
        double emergency_sec = 45.0,
        double half_life = 20.0
    ) : intended_holding_sec_(intended_sec),
        progressive_decay_start_sec_(decay_start_sec),
        emergency_timeout_sec_(emergency_sec),
        half_life_sec_(half_life) {
        closed_holding_durations_sec_.reserve(4096);
    }

    void record_closed_position(double holding_duration_sec) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (holding_duration_sec >= 0.0) {
            closed_holding_durations_sec_.push_back(holding_duration_sec);
        }
    }

    void get_holding_duration_distribution(
        double* out_p50_sec,
        double* out_p95_sec,
        double* out_mean_sec
    ) const {
        std::lock_guard<std::mutex> lock(mutex_);
        if (closed_holding_durations_sec_.empty()) {
            if (out_p50_sec) *out_p50_sec = intended_holding_sec_;
            if (out_p95_sec) *out_p95_sec = intended_holding_sec_ * 3.0;
            if (out_mean_sec) *out_mean_sec = intended_holding_sec_;
            return;
        }

        std::vector<double> sorted = closed_holding_durations_sec_;
        std::sort(sorted.begin(), sorted.end());
        size_t n = sorted.size();
        size_t p50_idx = n / 2;
        size_t p95_idx = static_cast<size_t>(n * 0.95);
        if (p95_idx >= n) p95_idx = n - 1;

        double sum = std::accumulate(sorted.begin(), sorted.end(), 0.0);
        if (out_p50_sec) *out_p50_sec = sorted[p50_idx];
        if (out_p95_sec) *out_p95_sec = sorted[p95_idx];
        if (out_mean_sec) *out_mean_sec = sum / n;
    }

    /**
     * Calculates the progressive time-decay exit price.
     * If holding_time <= decay_start_sec, returns original initial_target_price.
     * If decay_start_sec < holding_time < emergency_timeout_sec:
     *   Exponentially decays exit price toward current_mid:
     *   P_exit(t) = P_target * exp(-lambda * delta_t) + P_mid * (1 - exp(-lambda * delta_t))
     * If holding_time >= emergency_timeout_sec:
     *   Sets emergency_market_exit = true and targets crossing price (mid or crossing spread)
     */
    void evaluate_time_decay_exit(
        int32_t position_side, // +1 Long, -1 Short
        double entry_price,
        double initial_target_price,
        double current_mid,
        double holding_time_sec,
        double* out_adjusted_exit_price,
        int* out_emergency_market_exit
    ) const noexcept {
        if (out_emergency_market_exit) *out_emergency_market_exit = 0;
        if (entry_price <= 0.0 || current_mid <= 0.0) {
            if (out_adjusted_exit_price) *out_adjusted_exit_price = initial_target_price;
            return;
        }

        // Hard cutoff check: >= 45 seconds triggers emergency market sweep
        if (holding_time_sec >= emergency_timeout_sec_) {
            if (out_emergency_market_exit) *out_emergency_market_exit = 1;
            // Cross 1 tick / aggressive mid sweep to purge inventory
            if (out_adjusted_exit_price) *out_adjusted_exit_price = current_mid;
            return;
        }

        // Fresh scalp: within initial buffer window
        if (holding_time_sec <= progressive_decay_start_sec_) {
            if (out_adjusted_exit_price) *out_adjusted_exit_price = initial_target_price;
            return;
        }

        // Progressive decay window (15s to 45s):
        // Decays toward current_mid with rate lambda = ln(2) / half_life
        const double delta_t = holding_time_sec - progressive_decay_start_sec_;
        const double lambda = std::log(2.0) / std::max(1.0, half_life_sec_);
        const double weight_target = std::exp(-lambda * delta_t);
        const double weight_mid = 1.0 - weight_target;

        double decayed_price = (initial_target_price * weight_target) + (current_mid * weight_mid);

        // Sanity boundary: for Long, exit price shouldn't be worse than mid; for Short, shouldn't be above mid
        if (position_side > 0) {
            decayed_price = std::max(current_mid, decayed_price);
        } else {
            decayed_price = std::min(current_mid, decayed_price);
        }

        if (out_adjusted_exit_price) *out_adjusted_exit_price = decayed_price;
    }
};

} // namespace hft
} // namespace tango
