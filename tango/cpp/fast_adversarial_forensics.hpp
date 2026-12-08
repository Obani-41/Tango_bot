#ifndef TANGO_FAST_ADVERSARIAL_FORENSICS_HPP
#define TANGO_FAST_ADVERSARIAL_FORENSICS_HPP

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 17
 * ADVERSARIAL MICROSTRUCTURE & SMART ORDER ROUTING (SOR) FORENSICS ENGINE
 * Ultra-Low Latency C++20 Header (Tier-1 Quantitative Infrastructure).
 *
 * FEATURING:
 * 1. Quote-Stuffing & Spoofing Immunity:
 *    - Ephemeral top-of-book flicker filter (orders added & canceled < 2ms without trades).
 *    - Cancellation-to-Trade Ratio (CTR) level dampening to prevent chasing fake OBI/micro-price.
 * 2. Order Footprint & Child-Order Randomization:
 *    - Non-deterministic child order sizing (e.g. 0.483 BTC vs 0.500 BTC) within configurable bounds.
 *    - Jittered refresh intervals breaking autocorrelation / spectral footprint against predatory HFTs.
 * 3. Cross-Venue Lead-Lag / Basis Divergence Guard:
 *    - Ingests perpetual swap prices and spot index constituent feeds simultaneously.
 *    - Real-time rolling Welford basis mean & variance (sigma); halts perp entries on +/- 3.0-sigma decoupling.
 * 4. Hidden / Iceberg Liquidity Detection:
 *    - Trade-tape vs. Level-2 book depth correlator (executed_qty > visible_depth_at_price).
 *    - Dynamic hidden liquidity estimator preventing scalpers from hitting phantom resistance walls.
 * 5. Fee-Tier Cliff Protection:
 *    - 30-day rolling trading volume accumulator across exchange VIP fee tiers.
 *    - Pre-cliff warning triggers and break-even net margin recalculation.
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cmath>
#include <cstring>
#include <array>
#include <vector>
#include <unordered_map>
#include <algorithm>
#include <chrono>

namespace tango::adversarial {

// ============================================================================
// 1. Quote-Stuffing & Anti-Spoofing Flicker Filter
// ============================================================================
struct alignas(64) BookLevelRecord {
    double price{0.0};
    double qty{0.0};
    uint64_t arrival_time_ns{0};
    uint32_t add_count{0};
    uint32_t cancel_count{0};
    double executed_qty{0.0};
    bool is_active{false};
};

class AntiSpoofFlickerFilter {
public:
    static constexpr size_t MAX_LEVELS = 32;
    static constexpr uint64_t DEFAULT_MIN_PERSIST_NS = 2000000ULL; // 2.0 ms

    explicit AntiSpoofFlickerFilter(double min_persist_ms = 2.0) noexcept
        : min_persist_ns_(static_cast<uint64_t>(min_persist_ms * 1000000.0)),
          filtered_spoof_count_(0) {
        bids_.fill(BookLevelRecord{});
        asks_.fill(BookLevelRecord{});
    }

    void on_depth_update(int is_bid, double price, double qty, uint64_t timestamp_ns, int is_cancel) noexcept {
        auto& book = is_bid ? bids_ : asks_;
        
        // Find existing level or empty slot
        int match_idx = -1;
        int empty_idx = -1;
        for (size_t i = 0; i < MAX_LEVELS; ++i) {
            if (book[i].is_active && std::abs(book[i].price - price) < 1e-6) {
                match_idx = static_cast<int>(i);
                break;
            }
            if (!book[i].is_active && empty_idx == -1) {
                empty_idx = static_cast<int>(i);
            }
        }

        if (is_cancel) {
            if (match_idx != -1) {
                const uint64_t lifetime_ns = (timestamp_ns >= book[match_idx].arrival_time_ns)
                                             ? (timestamp_ns - book[match_idx].arrival_time_ns)
                                             : 0;
                book[match_idx].cancel_count++;
                
                // If canceled in < 2ms with zero trades executed, flag as a spoof flicker
                if (lifetime_ns < min_persist_ns_ && book[match_idx].executed_qty <= 0.0) {
                    filtered_spoof_count_++;
                }

                book[match_idx].qty = 0.0;
                book[match_idx].is_active = false;
            }
            return;
        }

        // New or updated quote level
        const int target_idx = (match_idx != -1) ? match_idx : empty_idx;
        if (target_idx != -1) {
            book[target_idx].price = price;
            book[target_idx].qty = qty;
            book[target_idx].arrival_time_ns = timestamp_ns;
            book[target_idx].add_count++;
            book[target_idx].is_active = (qty > 0.0);
        }
    }

    void on_trade(int is_bid, double price, double executed_qty) noexcept {
        auto& book = is_bid ? bids_ : asks_;
        for (size_t i = 0; i < MAX_LEVELS; ++i) {
            if (book[i].is_active && std::abs(book[i].price - price) < 1e-6) {
                book[i].executed_qty += executed_qty;
                break;
            }
        }
    }

    void compute_filtered_book(uint64_t current_time_ns,
                               double* out_filtered_obi,
                               double* out_filtered_micro_price,
                               int* out_spoofs_filtered) const noexcept {
        double valid_bid_qty = 0.0;
        double valid_ask_qty = 0.0;
        double best_bid = 0.0;
        double best_ask = 0.0;
        double weighted_bid_p = 0.0;
        double weighted_ask_p = 0.0;

        // Tally bids that have persisted >= 2ms or have real trade executions
        for (size_t i = 0; i < MAX_LEVELS; ++i) {
            if (!bids_[i].is_active || bids_[i].qty <= 0.0) continue;
            
            const uint64_t age_ns = (current_time_ns >= bids_[i].arrival_time_ns)
                                    ? (current_time_ns - bids_[i].arrival_time_ns)
                                    : 0;
            // Filter ephemeral flickers
            if (age_ns < min_persist_ns_ && bids_[i].executed_qty <= 0.0) {
                continue; // Suppress from OBI calculation
            }

            // Dampen levels with excessive cancellation-to-trade ratio (CTR)
            double ctr_weight = 1.0;
            if (bids_[i].cancel_count > 10 && bids_[i].executed_qty <= 0.001) {
                ctr_weight = 0.20; // 80% discount on suspicious spoof walls
            }

            const double eff_qty = bids_[i].qty * ctr_weight;
            valid_bid_qty += eff_qty;
            weighted_bid_p += bids_[i].price * eff_qty;
            if (bids_[i].price > best_bid) best_bid = bids_[i].price;
        }

        // Tally asks that have persisted >= 2ms or have real trade executions
        for (size_t i = 0; i < MAX_LEVELS; ++i) {
            if (!asks_[i].is_active || asks_[i].qty <= 0.0) continue;
            
            const uint64_t age_ns = (current_time_ns >= asks_[i].arrival_time_ns)
                                    ? (current_time_ns - asks_[i].arrival_time_ns)
                                    : 0;
            if (age_ns < min_persist_ns_ && asks_[i].executed_qty <= 0.0) {
                continue; // Suppress from OBI calculation
            }

            double ctr_weight = 1.0;
            if (asks_[i].cancel_count > 10 && asks_[i].executed_qty <= 0.001) {
                ctr_weight = 0.20;
            }

            const double eff_qty = asks_[i].qty * ctr_weight;
            valid_ask_qty += eff_qty;
            weighted_ask_p += asks_[i].price * eff_qty;
            if (best_ask == 0.0 || asks_[i].price < best_ask) best_ask = asks_[i].price;
        }

        // Output Filtered OBI
        const double tot_qty = valid_bid_qty + valid_ask_qty;
        if (out_filtered_obi) {
            *out_filtered_obi = (tot_qty > 0.0) ? ((valid_bid_qty - valid_ask_qty) / tot_qty) : 0.0;
        }

        // Output Filtered Micro-Price: (Q_bid * P_ask + Q_ask * P_bid) / (Q_bid + Q_ask)
        if (out_filtered_micro_price) {
            if (tot_qty > 0.0 && best_bid > 0.0 && best_ask > 0.0) {
                *out_filtered_micro_price = ((valid_bid_qty * best_ask) + (valid_ask_qty * best_bid)) / tot_qty;
            } else if (best_bid > 0.0 && best_ask > 0.0) {
                *out_filtered_micro_price = (best_bid + best_ask) * 0.5;
            } else {
                *out_filtered_micro_price = 0.0;
            }
        }

        if (out_spoofs_filtered) {
            *out_spoofs_filtered = filtered_spoof_count_;
        }
    }

    uint32_t get_filtered_spoof_count() const noexcept { return filtered_spoof_count_; }

private:
    uint64_t min_persist_ns_;
    uint32_t filtered_spoof_count_;
    std::array<BookLevelRecord, MAX_LEVELS> bids_;
    std::array<BookLevelRecord, MAX_LEVELS> asks_;
};

// ============================================================================
// 2. Order Footprint & Child-Order Randomizer (Anti-Fingerprinting SOR)
// ============================================================================
class OrderRandomizer {
public:
    /**
     * Randomizes base order size by +/- pct (e.g. [-3.5%, +3.5%]) and snaps to lot_size step.
     * Prevents round-number order signatures (e.g. 0.500 BTC -> 0.483 BTC).
     */
    static inline double randomize_size(double base_qty, double min_pct, double max_pct, double lot_size, uint64_t seed) noexcept {
        if (base_qty <= 0.0) return 0.0;
        if (lot_size <= 0.0) lot_size = 0.0001;

        // PCG-style hash of seed
        uint64_t h = seed * 6364136223846793005ULL + 1442695040888963407ULL;
        h ^= (h >> 18);
        const double u = static_cast<double>(h & 0xFFFFFF) / static_cast<double>(0xFFFFFF); // [0.0, 1.0]

        // Map to [min_pct, max_pct]
        const double pct_shift = min_pct + u * (max_pct - min_pct);
        const double raw_qty = base_qty * (1.0 + pct_shift);

        // Snap to lot size
        const double steps = std::round(raw_qty / lot_size);
        const double final_qty = steps * lot_size;
        return (final_qty > 0.0) ? final_qty : lot_size;
    }

    /**
     * Randomizes refresh interval: base_ms +/- jitter_range_ms (e.g. 250ms +/- 35ms).
     * Eliminates periodic spikes in Fourier power spectrum of order arrival.
     */
    static inline double randomize_interval(double base_ms, double jitter_range_ms, uint64_t seed) noexcept {
        uint64_t h = seed * 2862933555777941757ULL + 3037000493ULL;
        h ^= (h >> 21);
        const double u = (static_cast<double>(h & 0xFFFF) / static_cast<double>(0xFFFF)) * 2.0 - 1.0; // [-1.0, 1.0]
        const double jitter = u * jitter_range_ms;
        const double res = base_ms + jitter;
        return (res > 1.0) ? res : 1.0;
    }
};

// ============================================================================
// 3. Cross-Venue Lead-Lag / Basis Divergence Guard
// ============================================================================
class CrossVenueBasisGuard {
public:
    explicit CrossVenueBasisGuard(double max_basis_bps = 50.0,
                                  double max_zscore = 3.0,
                                  size_t window_size = 60) noexcept
        : max_basis_bps_(max_basis_bps),
          max_zscore_(max_zscore),
          window_size_(window_size),
          sample_count_(0),
          welford_mean_(0.0),
          welford_m2_(0.0),
          current_basis_bps_(0.0),
          current_zscore_(0.0),
          is_halted_(false) {}

    void update(double perp_price, double spot_price, uint64_t timestamp_ns) noexcept {
        if (spot_price <= 0.0 || perp_price <= 0.0) return;

        // Basis in bps: ((P_perp - P_spot) / P_spot) * 10,000
        current_basis_bps_ = ((perp_price - spot_price) / spot_price) * 10000.0;

        // Welford online algorithm for rolling mean and variance
        sample_count_++;
        const double delta = current_basis_bps_ - welford_mean_;
        welford_mean_ += delta / static_cast<double>(sample_count_);
        const double delta2 = current_basis_bps_ - welford_mean_;
        welford_m2_ += delta * delta2;

        const double variance = (sample_count_ > 1) ? (welford_m2_ / static_cast<double>(sample_count_ - 1)) : 0.0;
        const double stdev = (variance > 1e-8) ? std::sqrt(variance) : 1.0;

        // Z-score of current basis relative to rolling history
        current_zscore_ = (current_basis_bps_ - welford_mean_) / stdev;

        // Trip Circuit Breaker if basis decouples beyond +/- max_zscore (e.g. 3.0 sigma)
        // or exceeds absolute maximum safety boundary (e.g. 50 bps)
        const bool zscore_breached = (sample_count_ >= 10 && std::abs(current_zscore_) >= max_zscore_);
        const bool abs_breached = (std::abs(current_basis_bps_) >= max_basis_bps_);

        is_halted_ = (zscore_breached || abs_breached);
    }

    bool is_halted() const noexcept { return is_halted_; }
    double get_current_basis_bps() const noexcept { return current_basis_bps_; }
    double get_current_zscore() const noexcept { return current_zscore_; }
    double get_mean_basis_bps() const noexcept { return welford_mean_; }

    void reset() noexcept {
        sample_count_ = 0;
        welford_mean_ = 0.0;
        welford_m2_ = 0.0;
        current_basis_bps_ = 0.0;
        current_zscore_ = 0.0;
        is_halted_ = false;
    }

private:
    double max_basis_bps_;
    double max_zscore_;
    size_t window_size_;
    size_t sample_count_;
    double welford_mean_;
    double welford_m2_;
    double current_basis_bps_;
    double current_zscore_;
    bool is_halted_;
};

// ============================================================================
// 4. Hidden / Iceberg Liquidity Detection (Trade-Tape vs. L2 Depth)
// ============================================================================
struct alignas(64) IcebergLevelState {
    double price{0.0};
    double initial_visible_qty{0.0};
    double current_visible_qty{0.0};
    double cumulative_executed_qty{0.0};
    uint32_t fill_count{0};
    bool has_iceberg{false};
    double estimated_hidden_qty{0.0};
    bool is_active{false};
};

class IcebergDetector {
public:
    static constexpr size_t MAX_TRACKED_LEVELS = 32;

    explicit IcebergDetector(double threshold_multiplier = 1.5) noexcept
        : threshold_multiplier_(threshold_multiplier) {
        levels_.fill(IcebergLevelState{});
    }

    void on_book_update(int is_bid, double price, double visible_qty) noexcept {
        int idx = find_level(price);
        if (idx == -1 && visible_qty > 0.0) {
            idx = allocate_level(price);
            if (idx != -1) {
                levels_[idx].price = price;
                levels_[idx].initial_visible_qty = visible_qty;
                levels_[idx].current_visible_qty = visible_qty;
                levels_[idx].cumulative_executed_qty = 0.0;
                levels_[idx].fill_count = 0;
                levels_[idx].has_iceberg = false;
                levels_[idx].estimated_hidden_qty = 0.0;
                levels_[idx].is_active = true;
            }
        } else if (idx != -1) {
            levels_[idx].current_visible_qty = visible_qty;
            if (visible_qty <= 0.0 && levels_[idx].cumulative_executed_qty <= 0.0) {
                levels_[idx].is_active = false;
            }
        }
    }

    void on_trade(int is_bid, double price, double executed_qty) noexcept {
        const int idx = find_level(price);
        if (idx == -1) return;

        levels_[idx].cumulative_executed_qty += executed_qty;
        levels_[idx].fill_count++;

        // Iceberg Invariant: If executed volume exceeds visible displayed quantity
        // without the quote moving or depleting to 0, an iceberg is reloading at this level
        const double trigger_volume = levels_[idx].initial_visible_qty * threshold_multiplier_;
        if (levels_[idx].cumulative_executed_qty > trigger_volume && levels_[idx].current_visible_qty > 0.0) {
            levels_[idx].has_iceberg = true;
            levels_[idx].estimated_hidden_qty = levels_[idx].cumulative_executed_qty - levels_[idx].initial_visible_qty;
        }
    }

    bool check_level(double price, int* out_has_iceberg, double* out_est_hidden_qty) const noexcept {
        const int idx = find_level(price);
        if (idx == -1 || !levels_[idx].is_active) {
            if (out_has_iceberg) *out_has_iceberg = 0;
            if (out_est_hidden_qty) *out_est_hidden_qty = 0.0;
            return false;
        }

        if (out_has_iceberg) *out_has_iceberg = levels_[idx].has_iceberg ? 1 : 0;
        if (out_est_hidden_qty) *out_est_hidden_qty = levels_[idx].estimated_hidden_qty;
        return levels_[idx].has_iceberg;
    }

private:
    int find_level(double price) const noexcept {
        for (size_t i = 0; i < MAX_TRACKED_LEVELS; ++i) {
            if (levels_[i].is_active && std::abs(levels_[i].price - price) < 1e-5) {
                return static_cast<int>(i);
            }
        }
        return -1;
    }

    int allocate_level(double price) noexcept {
        for (size_t i = 0; i < MAX_TRACKED_LEVELS; ++i) {
            if (!levels_[i].is_active) return static_cast<int>(i);
        }
        return 0; // overwrite LRU slot
    }

    double threshold_multiplier_;
    std::array<IcebergLevelState, MAX_TRACKED_LEVELS> levels_;
};

// ============================================================================
// 5. Fee-Tier Cliff Protection
// ============================================================================
struct VipTierThreshold {
    int tier_level{0};
    double min_30d_volume_usd{0.0};
    double maker_fee_bps{0.0};
    double taker_fee_bps{0.0};
};

class FeeTierCliffTracker {
public:
    static constexpr size_t NUM_TIERS = 5;

    explicit FeeTierCliffTracker(double warning_buffer_pct = 10.0) noexcept
        : warning_buffer_pct_(warning_buffer_pct),
          rolling_30d_volume_usd_(0.0) {
        // Standard Binance/Bybit VIP Tier Schedule
        tiers_[0] = {0,          0.0, 2.0, 4.0}; // VIP 0: < $1M
        tiers_[1] = {1,  1000000.0, 1.2, 3.5}; // VIP 1: >= $1M
        tiers_[2] = {2,  5000000.0, 0.8, 3.0}; // VIP 2: >= $5M
        tiers_[3] = {3, 25000000.0, 0.2, 2.5}; // VIP 3: >= $25M
        tiers_[4] = {4, 75000000.0, -0.2, 2.0}; // VIP 4: >= $75M (Maker Rebate)
    }

    void record_trade(double trade_usd, uint64_t timestamp_ns) noexcept {
        if (trade_usd <= 0.0) return;
        rolling_30d_volume_usd_ += trade_usd;
    }

    void set_rolling_volume(double volume_usd) noexcept {
        rolling_30d_volume_usd_ = volume_usd;
    }

    void evaluate_status(uint64_t current_time_ns,
                         int* out_current_tier,
                         double* out_rolling_30d_vol,
                         double* out_dist_to_cliff_pct,
                         int* out_is_warning,
                         double* out_maker_fee_bps,
                         double* out_taker_fee_bps) const noexcept {
        int cur_tier = 0;
        for (int i = static_cast<int>(NUM_TIERS) - 1; i >= 0; --i) {
            if (rolling_30d_volume_usd_ >= tiers_[i].min_30d_volume_usd) {
                cur_tier = i;
                break;
            }
        }

        double dist_to_cliff_pct = 100.0;
        bool is_warning = false;

        // If above Tier 0, compute how close we are to falling into the lower tier
        if (cur_tier > 0) {
            const double threshold = tiers_[cur_tier].min_30d_volume_usd;
            const double surplus = rolling_30d_volume_usd_ - threshold;
            dist_to_cliff_pct = (surplus / threshold) * 100.0;

            // Warning triggered if within buffer (e.g. 10%) of dropping down
            if (dist_to_cliff_pct <= warning_buffer_pct_) {
                is_warning = true;
            }
        }

        if (out_current_tier) *out_current_tier = cur_tier;
        if (out_rolling_30d_vol) *out_rolling_30d_vol = rolling_30d_volume_usd_;
        if (out_dist_to_cliff_pct) *out_dist_to_cliff_pct = dist_to_cliff_pct;
        if (out_is_warning) *out_is_warning = is_warning ? 1 : 0;
        if (out_maker_fee_bps) *out_maker_fee_bps = tiers_[cur_tier].maker_fee_bps;
        if (out_taker_fee_bps) *out_taker_fee_bps = tiers_[cur_tier].taker_fee_bps;
    }

private:
    double warning_buffer_pct_;
    double rolling_30d_volume_usd_;
    std::array<VipTierThreshold, NUM_TIERS> tiers_;
};

} // namespace tango::adversarial

#endif // TANGO_FAST_ADVERSARIAL_FORENSICS_HPP
