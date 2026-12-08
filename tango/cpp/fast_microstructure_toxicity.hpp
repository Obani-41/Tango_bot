#ifndef TANGO_FAST_MICROSTRUCTURE_TOXICITY_HPP
#define TANGO_FAST_MICROSTRUCTURE_TOXICITY_HPP

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 24
 * QUANTITATIVE MICROSTRUCTURE & ORDER FLOW TOXICITY PHYSICS ENGINE
 * Ultra-Low Latency C++20 Header (Tier-1 Quantitative Infrastructure).
 *
 * FEATURING:
 * 1. Real-Time VPIN (Volume-Synchronized Probability of Informed Trading):
 *    - Volume-bucketed order imbalance over rolling N=20 buckets.
 *    - High-frequency trade-sign autocorrelation (rho_1) detecting institutional sweeps.
 *    - Automatically triggers passive quote widening or quote withdrawal on toxicity.
 * 2. Queue-Jump & Pennying Detection Engine:
 *    - Detects predatory micro-orders (<= 0.005 size) jumping 1 tick in front of our quote.
 *    - Tracks 200 ms rolling pennying frequency; trips dynamic pegging or IOC taker counter.
 * 3. Cross-Asset Contagion & Lead-Lag Filter:
 *    - Sub-second (500 ms) momentum and realized volatility monitor on BTC/USDT lead feed.
 *    - Instantly pauses altcoin entries (SOL/ETH) when BTC moves > 0.4% in < 1 second.
 * 4. Effective Spread vs Quoted Spread Realization (TCA Engine):
 *    - Computes 2 * side * (P_fill - P_mid_send) / (P_ask_send - P_bid_send).
 *    - Flags structural execution slippage when Effective / Quoted > 1.25.
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cmath>
#include <array>
#include <vector>
#include <deque>
#include <algorithm>
#include <numeric>
#include <chrono>

namespace tango::microstructure {

// ============================================================================
// 1. Real-Time VPIN & Order Flow Toxicity Engine
// ============================================================================
struct alignas(64) VpinBucket {
    double buy_vol{0.0};
    double sell_vol{0.0};
    double total_vol{0.0};
    bool is_complete{false};
};

class VpinToxicityEngine {
public:
    static constexpr size_t NUM_BUCKETS = 20;
    static constexpr size_t AUTOCORR_WINDOW = 50;

    explicit VpinToxicityEngine(double bucket_vol = 50.0, double toxicity_threshold = 0.65) noexcept
        : bucket_size_(bucket_vol),
          toxicity_threshold_(toxicity_threshold),
          current_buy_vol_(0.0),
          current_sell_vol_(0.0),
          current_bucket_idx_(0),
          completed_buckets_count_(0),
          last_vpin_(0.0),
          last_autocorr_(0.0),
          trade_history_idx_(0) {
        buckets_.fill(VpinBucket{});
        trade_signs_.fill(0);
    }

    /**
     * Ingests trade print. Side: +1 for buyer-initiated, -1 for seller-initiated.
     */
    void on_trade(double price, double qty, int32_t side, uint64_t timestamp_ns) noexcept {
        (void)price;
        (void)timestamp_ns;
        if (qty <= 0.0) return;

        // 1. Record trade sign for autocorrelation
        trade_signs_[trade_history_idx_ % AUTOCORR_WINDOW] = (side >= 0) ? 1 : -1;
        trade_history_idx_++;

        // 2. Accumulate volume into current bucket
        double remaining_qty = qty;
        while (remaining_qty > 0.0) {
            const double current_total = current_buy_vol_ + current_sell_vol_;
            const double space_in_bucket = bucket_size_ - current_total;

            if (remaining_qty < space_in_bucket) {
                if (side >= 0) current_buy_vol_ += remaining_qty;
                else current_sell_vol_ += remaining_qty;
                remaining_qty = 0.0;
            } else {
                // Fill remainder of bucket
                if (side >= 0) current_buy_vol_ += space_in_bucket;
                else current_sell_vol_ += space_in_bucket;

                // Close current bucket
                auto& b = buckets_[current_bucket_idx_ % NUM_BUCKETS];
                b.buy_vol = current_buy_vol_;
                b.sell_vol = current_sell_vol_;
                b.total_vol = bucket_size_;
                b.is_complete = true;

                current_bucket_idx_++;
                completed_buckets_count_++;

                // Reset accumulator for next bucket
                current_buy_vol_ = 0.0;
                current_sell_vol_ = 0.0;
                remaining_qty -= space_in_bucket;
            }
        }

        // Recalculate VPIN and Trade-Sign Autocorrelation
        compute_metrics();
    }

    bool is_toxic_flow() const noexcept {
        return (last_vpin_ >= toxicity_threshold_) || (last_autocorr_ >= 0.40);
    }

    double quote_widening_factor() const noexcept {
        if (last_vpin_ >= 0.75 || last_autocorr_ >= 0.55) return 2.5; // Extreme toxicity: widen 2.5x
        if (last_vpin_ >= toxicity_threshold_ || last_autocorr_ >= 0.40) return 1.75; // Moderate toxicity: widen 1.75x
        return 1.0; // Normal flow
    }

    double vpin() const noexcept { return last_vpin_; }
    double trade_autocorrelation() const noexcept { return last_autocorr_; }

private:
    void compute_metrics() noexcept {
        // 1. Compute VPIN = sum(|V_buy - V_sell|) / (N * V)
        const size_t active_buckets = std::min(completed_buckets_count_, NUM_BUCKETS);
        if (active_buckets > 0) {
            double total_imbalance = 0.0;
            for (size_t i = 0; i < active_buckets; ++i) {
                const auto& b = buckets_[i];
                total_imbalance += std::abs(b.buy_vol - b.sell_vol);
            }
            last_vpin_ = total_imbalance / (static_cast<double>(active_buckets) * bucket_size_);
        }

        // 2. Compute Lag-1 Autocorrelation of trade signs (rho_1)
        const size_t n_signs = std::min(trade_history_idx_, AUTOCORR_WINDOW);
        if (n_signs >= 10) {
            double sum = 0.0;
            for (size_t i = 0; i < n_signs; ++i) sum += trade_signs_[i];
            const double mean = sum / static_cast<double>(n_signs);

            double numerator = 0.0;
            double denominator = 0.0;
            for (size_t i = 1; i < n_signs; ++i) {
                numerator += (trade_signs_[i] - mean) * (trade_signs_[i - 1] - mean);
            }
            for (size_t i = 0; i < n_signs; ++i) {
                denominator += (trade_signs_[i] - mean) * (trade_signs_[i] - mean);
            }

            last_autocorr_ = (denominator > 1e-9) ? (numerator / denominator) : 0.0;
        }
    }

    double bucket_size_;
    double toxicity_threshold_;
    double current_buy_vol_;
    double current_sell_vol_;
    size_t current_bucket_idx_;
    size_t completed_buckets_count_;
    double last_vpin_;
    double last_autocorr_;
    size_t trade_history_idx_;
    std::array<VpinBucket, NUM_BUCKETS> buckets_;
    std::array<int32_t, AUTOCORR_WINDOW> trade_signs_;
};

// ============================================================================
// 2. Queue-Jump & Pennying Detection Engine
// ============================================================================
enum class PennyingResponseAction : uint8_t {
    NONE = 0,
    SWITCH_TO_DYNAMIC_PEG = 1,
    SWITCH_TO_IOC_TAKER = 2
};

struct PennyingEvent {
    uint64_t timestamp_ns{0};
    double penny_price{0.0};
    double penny_qty{0.0};
};

class PennyingAndQueueJumpDetector {
public:
    static constexpr size_t MAX_EVENTS = 16;
    static constexpr uint64_t WINDOW_NS = 200'000'000ULL; // 200 ms rolling window

    explicit PennyingAndQueueJumpDetector(double tick_size = 0.10, double micro_size_thresh = 0.005) noexcept
        : tick_size_(tick_size),
          micro_size_thresh_(micro_size_thresh),
          active_quote_price_(0.0),
          active_quote_side_(0),
          recent_pennying_count_(0),
          event_head_(0) {
        events_.fill(PennyingEvent{});
    }

    void set_active_quote(double price, int32_t side) noexcept {
        active_quote_price_ = price;
        active_quote_side_ = side;
    }

    /**
     * Inspects incoming top-of-book depth update to detect predatory pennying.
     */
    void on_depth_update(double best_price, double best_qty, int32_t side, uint64_t timestamp_ns) noexcept {
        if (active_quote_price_ <= 0.0 || active_quote_side_ != side) return;

        bool is_pennying = false;
        if (side > 0) {
            // Bid pennying: competing bot posts at active_quote + 1 tick with micro size
            if (best_price > active_quote_price_ && 
                std::abs(best_price - (active_quote_price_ + tick_size_)) < 1e-4 && 
                best_qty <= micro_size_thresh_) {
                is_pennying = true;
            }
        } else {
            // Ask pennying: competing bot posts at active_quote - 1 tick with micro size
            if (best_price < active_quote_price_ && 
                std::abs(best_price - (active_quote_price_ - tick_size_)) < 1e-4 && 
                best_qty <= micro_size_thresh_) {
                is_pennying = true;
            }
        }

        if (is_pennying) {
            auto& ev = events_[event_head_ % MAX_EVENTS];
            ev.timestamp_ns = timestamp_ns;
            ev.penny_price = best_price;
            ev.penny_qty = best_qty;
            event_head_++;
        }

        // Clean expired events older than 200 ms
        uint32_t count = 0;
        const size_t total = std::min(event_head_, MAX_EVENTS);
        for (size_t i = 0; i < total; ++i) {
            const auto& ev = events_[i];
            if (timestamp_ns >= ev.timestamp_ns && (timestamp_ns - ev.timestamp_ns) <= WINDOW_NS) {
                count++;
            }
        }
        recent_pennying_count_ = count;
    }

    PennyingResponseAction evaluate_action() const noexcept {
        if (recent_pennying_count_ >= 5) return PennyingResponseAction::SWITCH_TO_IOC_TAKER;
        if (recent_pennying_count_ >= 3) return PennyingResponseAction::SWITCH_TO_DYNAMIC_PEG;
        return PennyingResponseAction::NONE;
    }

    uint32_t pennying_count() const noexcept { return recent_pennying_count_; }

private:
    double tick_size_;
    double micro_size_thresh_;
    double active_quote_price_;
    int32_t active_quote_side_;
    uint32_t recent_pennying_count_;
    size_t event_head_;
    std::array<PennyingEvent, MAX_EVENTS> events_;
};

// ============================================================================
// 3. Cross-Asset Contagion & Lead-Lag Filter
// ============================================================================
struct PriceSample {
    uint64_t timestamp_ns{0};
    double price{0.0};
};

class CrossAssetContagionFilter {
public:
    static constexpr size_t MAX_SAMPLES = 64;
    static constexpr uint64_t HORIZON_500MS_NS = 500'000'000ULL;
    static constexpr uint64_t MAX_WINDOW_1S_NS = 1'000'000'000ULL;

    explicit CrossAssetContagionFilter(double max_move_pct = 0.40) noexcept
        : max_move_pct_(max_move_pct),
          last_momentum_pct_(0.0),
          last_realized_vol_(0.0),
          is_contagion_tripped_(false),
          sample_head_(0) {
        samples_.fill(PriceSample{});
    }

    /**
     * Ingests BTC/USDT lead price feed.
     */
    void on_lead_asset_tick(double price, uint64_t timestamp_ns) noexcept {
        if (price <= 0.0) return;

        auto& s = samples_[sample_head_ % MAX_SAMPLES];
        s.timestamp_ns = timestamp_ns;
        s.price = price;
        sample_head_++;

        // Compute 500ms momentum: find sample closest to [now - 500ms] within 1s window
        double p_500ms_ago = price;
        const size_t total = std::min(sample_head_, MAX_SAMPLES);
        uint64_t best_diff = UINT64_MAX;
        for (size_t i = 0; i < total; ++i) {
            const auto& prev = samples_[i];
            if (timestamp_ns >= prev.timestamp_ns) {
                uint64_t age = timestamp_ns - prev.timestamp_ns;
                if (age >= HORIZON_500MS_NS && age <= MAX_WINDOW_1S_NS) {
                    uint64_t diff = age - HORIZON_500MS_NS;
                    if (diff < best_diff) {
                        best_diff = diff;
                        p_500ms_ago = prev.price;
                    }
                }
            }
        }

        last_momentum_pct_ = (p_500ms_ago > 0.0)
                                 ? (std::abs((price - p_500ms_ago) / p_500ms_ago) * 100.0)
                                 : 0.0;

        // Trip contagion if BTC moves > 0.4% in 500ms - 1s
        if (last_momentum_pct_ >= max_move_pct_) {
            is_contagion_tripped_ = true;
        } else {
            // Decay trip state if momentum stabilizes below 0.15%
            if (last_momentum_pct_ < 0.15) {
                is_contagion_tripped_ = false;
            }
        }
    }

    bool should_pause_altcoin() const noexcept { return is_contagion_tripped_; }
    double lead_momentum_pct() const noexcept { return last_momentum_pct_; }
    void reset() noexcept { is_contagion_tripped_ = false; }

private:
    double max_move_pct_;
    double last_momentum_pct_;
    double last_realized_vol_;
    bool is_contagion_tripped_;
    size_t sample_head_;
    std::array<PriceSample, MAX_SAMPLES> samples_;
};

// ============================================================================
// 4. Effective Spread vs Quoted Spread Realization (TCA Engine)
// ============================================================================
struct SpreadRealizationRecord {
    double effective_spread{0.0};
    double quoted_spread{0.0};
    double realization_ratio{1.0};
    bool is_excessive_slippage{false};
};

class SpreadRealizationTcaEngine {
public:
    static constexpr size_t ROLLING_WINDOW = 32;

    explicit SpreadRealizationTcaEngine(double threshold_ratio = 1.25) noexcept
        : threshold_ratio_(threshold_ratio),
          rolling_ratio_mean_(1.0),
          excessive_slippage_count_(0),
          sample_head_(0) {
        history_.fill(SpreadRealizationRecord{});
    }

    /**
     * Ingests executed taker fill:
     * Effective Spread = 2 * side * (fill_price - mid_at_order_send)
     * Quoted Spread = ask_at_send - bid_at_send
     */
    SpreadRealizationRecord record_taker_fill(
        double fill_price,
        double mid_at_send,
        double bid_at_send,
        double ask_at_send,
        int32_t side // +1 for BUY, -1 for SELL
    ) noexcept {
        SpreadRealizationRecord rec;
        if (ask_at_send <= bid_at_send || mid_at_send <= 0.0) {
            return rec;
        }

        const double dir = (side >= 0) ? 1.0 : -1.0;
        rec.effective_spread = 2.0 * dir * (fill_price - mid_at_send);
        rec.quoted_spread = (ask_at_send - bid_at_send);

        rec.realization_ratio = (rec.quoted_spread > 1e-9)
                                    ? (rec.effective_spread / rec.quoted_spread)
                                    : 1.0;

        rec.is_excessive_slippage = (rec.realization_ratio > threshold_ratio_);

        history_[sample_head_ % ROLLING_WINDOW] = rec;
        sample_head_++;

        if (rec.is_excessive_slippage) {
            excessive_slippage_count_++;
        }

        // Update rolling mean
        double sum = 0.0;
        const size_t n = std::min(sample_head_, ROLLING_WINDOW);
        for (size_t i = 0; i < n; ++i) {
            sum += history_[i].realization_ratio;
        }
        rolling_ratio_mean_ = sum / static_cast<double>(n);

        return rec;
    }

    bool has_structural_slippage() const noexcept {
        return (rolling_ratio_mean_ > threshold_ratio_);
    }

    double rolling_ratio() const noexcept { return rolling_ratio_mean_; }
    uint64_t excessive_count() const noexcept { return excessive_slippage_count_; }

private:
    double threshold_ratio_;
    double rolling_ratio_mean_;
    uint64_t excessive_slippage_count_;
    size_t sample_head_;
    std::array<SpreadRealizationRecord, ROLLING_WINDOW> history_;
};

} // namespace tango::microstructure

#endif // TANGO_FAST_MICROSTRUCTURE_TOXICITY_HPP
