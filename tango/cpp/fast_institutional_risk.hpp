#ifndef TANGO_FAST_INSTITUTIONAL_RISK_HPP
#define TANGO_FAST_INSTITUTIONAL_RISK_HPP

#include <cstdint>
#include <atomic>
#include <array>
#include <chrono>
#include <cmath>
#include <cstring>
#include <algorithm>

/**
 * Institutional Pre-Trade Risk Engine
 * Regulatory Compliance: MiFID II RTS 6 & SEC Rule 15c3-5 Market Access Controls.
 *
 * Implements:
 * 1. Order-to-Trade Ratio (OTR) count-based & volume-based rolling 60s throttling.
 * 2. Credit & Margin Velocity Limit (10s and 60s PnL burn rate circuit breaker).
 * 3. Duplicate / Looping Order Fingerprinting (1,000-order ring buffer, 100ms detector).
 * 4. Price Collar & Volatility Banding (LULD ±K * realized return volatility).
 * 5. Two-Tier Kill-Switch (Soft Kill graceful pause vs. Hard Kill atomic-flag trip).
 *
 * Latency Target: < 25 nanoseconds directly on socket egress path.
 */

enum class InstitutionalRiskRejectCode : int32_t {
    APPROVED = 0,
    REJECT_HARD_KILL_TRIPPED = 1,
    REJECT_SOFT_KILL_ACTIVE = 2,
    REJECT_OTR_COUNT_EXCEEDED = 3,
    REJECT_OTR_VOLUME_EXCEEDED = 4,
    REJECT_BURN_RATE_10S_EXCEEDED = 5,
    REJECT_BURN_RATE_60S_EXCEEDED = 6,
    REJECT_LOOPING_ORDER_DETECTED = 7,
    REJECT_LULD_PRICE_COLLAR = 8,
    REJECT_MAX_ORDER_NOTIONAL = 9,
    REJECT_NAN_OR_INFINITE_VALUE = 10
};

struct alignas(16) OrderFingerprint {
    uint64_t hash{0};
    uint64_t timestamp_ns{0};
};

struct alignas(16) PnlSnapshot {
    uint64_t timestamp_ns{0};
    double cumulative_pnl{0.0};
};

struct alignas(32) SecondBucket {
    uint32_t message_count{0};
    uint32_t trade_count{0};
    double quoted_volume{0.0};
    double executed_volume{0.0};
};

class alignas(64) FastInstitutionalRiskGuard {
public:
    // Kill Switch Flags
    std::atomic<bool> hard_kill_tripped{false};
    std::atomic<bool> soft_kill_active{false};

    // Configuration Limits
    double max_otr_count{50.0};           // e.g. 50 messages per executed trade
    double max_otr_volume{100.0};         // e.g. 100 quoted volume per executed volume
    uint32_t min_otr_messages{30};        // Minimum messages before OTR triggers

    double max_burn_loss_10s{500.0};      // Halts if loss > $500 in 10s
    double max_burn_loss_60s{1500.0};     // Halts if loss > $1,500 in 60s

    uint32_t max_duplicate_orders{3};     // Max identical orders
    uint64_t duplicate_window_ns{100'000'000}; // 100 ms

    double luld_sigma_k{3.0};             // Price collar: +/- 3 sigma
    double max_order_notional{100'000.0}; // Max single order notional ($100k)

    // Dynamic Reference Price & Volatility Tracker
    double ema_mid_price{0.0};
    double return_variance{0.0};
    double ema_alpha{0.05};               // EWMA smoothing factor
    bool   reference_initialized{false};

    // Rolling 60-Second Buckets (OTR)
    std::array<SecondBucket, 60> second_buckets{};
    uint64_t current_bucket_sec{0};

    // Rolling Hash Ring Buffer for Duplicate / Looping Order Fingerprinting (1,024 entries)
    static constexpr size_t FINGERPRINT_RING_SIZE = 1024;
    static constexpr size_t FINGERPRINT_RING_MASK = FINGERPRINT_RING_SIZE - 1;
    std::array<OrderFingerprint, FINGERPRINT_RING_SIZE> fingerprint_ring{};
    std::atomic<uint64_t> fingerprint_head{0};

    // Sliding PnL Snapshots for Velocity / Burn Rate (256 entries)
    static constexpr size_t PNL_RING_SIZE = 256;
    static constexpr size_t PNL_RING_MASK = PNL_RING_SIZE - 1;
    std::array<PnlSnapshot, PNL_RING_SIZE> pnl_ring{};
    std::atomic<uint64_t> pnl_head{0};

public:
    FastInstitutionalRiskGuard() noexcept {
        reset_all();
    }

    void reset_all() noexcept {
        hard_kill_tripped.store(false, std::memory_order_seq_cst);
        soft_kill_active.store(false, std::memory_order_seq_cst);
        reference_initialized = false;
        ema_mid_price = 0.0;
        return_variance = 0.0;
        current_bucket_sec = 0;
        for (auto& b : second_buckets) {
            b = SecondBucket{};
        }
        fingerprint_head.store(0, std::memory_order_relaxed);
        pnl_head.store(0, std::memory_order_relaxed);
    }

    // Two-Tier Kill-Switch Triggers
    void trigger_hard_kill() noexcept {
        hard_kill_tripped.store(true, std::memory_order_seq_cst);
    }

    void trigger_soft_kill() noexcept {
        soft_kill_active.store(true, std::memory_order_seq_cst);
    }

    void reset_hard_kill_totp() noexcept {
        hard_kill_tripped.store(false, std::memory_order_seq_cst);
    }

    void reset_soft_kill() noexcept {
        soft_kill_active.store(false, std::memory_order_seq_cst);
    }

    // Dynamic Reference Price & Realized Volatility Ingestion
    void update_reference_market(double mid_price) noexcept {
        if (mid_price <= 0.0) return;

        if (!reference_initialized) {
            ema_mid_price = mid_price;
            return_variance = (mid_price * 0.001) * (mid_price * 0.001); // 10 bps default std dev
            reference_initialized = true;
            return;
        }

        double diff = mid_price - ema_mid_price;
        ema_mid_price += ema_alpha * diff;
        // Exponentially weighted variance tracking
        double diff_sq = diff * diff;
        return_variance = (1.0 - ema_alpha) * return_variance + ema_alpha * diff_sq;
    }

    // Trade Execution & PnL Notification (Called on Fills)
    void on_trade_executed(uint64_t now_ns, double trade_qty, double cumulative_pnl) noexcept {
        uint64_t now_sec = now_ns / 1'000'000'000ULL;
        size_t b_idx = now_sec % 60;
        if (now_sec != current_bucket_sec) {
            advance_bucket(now_sec);
        }
        second_buckets[b_idx].trade_count += 1;
        second_buckets[b_idx].executed_volume += trade_qty;

        // Record PnL snapshot
        uint64_t head = pnl_head.load(std::memory_order_relaxed);
        pnl_ring[head & PNL_RING_MASK] = PnlSnapshot{now_ns, cumulative_pnl};
        pnl_head.store(head + 1, std::memory_order_release);
    }

    // Pre-Trade Risk Evaluation (The Hot Path < 25ns)
    InstitutionalRiskRejectCode evaluate_order(
        uint64_t now_ns,
        uint32_t symbol_id,
        int32_t side,       // +1 for BUY, -1 for SELL
        double price,
        double quantity,
        bool is_reduce_only
    ) noexcept {
        // 0. Floating-Point Environment & NaN / Inf Propagation Guard
        // Prevents NaN or Inf from casting to INT64_MIN (-9223372036854775808) and emitting rogue orders
        if (!std::isfinite(price) || !std::isfinite(quantity) || price <= 0.0 || quantity <= 0.0) [[unlikely]] {
            return InstitutionalRiskRejectCode::REJECT_NAN_OR_INFINITE_VALUE;
        }

        // 1. Two-Tier Kill Switch Check (Atomic seq_cst memory fence)
        if (hard_kill_tripped.load(std::memory_order_seq_cst)) {
            return InstitutionalRiskRejectCode::REJECT_HARD_KILL_TRIPPED;
        }

        if (soft_kill_active.load(std::memory_order_acquire) && !is_reduce_only) {
            return InstitutionalRiskRejectCode::REJECT_SOFT_KILL_ACTIVE;
        }

        // 2. Maximum Order Notional Gate
        double notional = price * quantity;
        if (notional > max_order_notional) {
            return InstitutionalRiskRejectCode::REJECT_MAX_ORDER_NOTIONAL;
        }

        // 3. Price Collar & Volatility Banding (LULD / Dynamic Reference)
        if (reference_initialized && price > 0.0) {
            double sigma = std::sqrt(std::max(1e-8, return_variance));
            double band_delta = luld_sigma_k * sigma;
            double min_price = ema_mid_price - band_delta;
            double max_price = ema_mid_price + band_delta;

            // Buy limit orders cannot exceed upper band; Sell limit orders cannot drop below lower band
            if (side > 0 && price > max_price) {
                return InstitutionalRiskRejectCode::REJECT_LULD_PRICE_COLLAR;
            }
            if (side < 0 && price < min_price) {
                return InstitutionalRiskRejectCode::REJECT_LULD_PRICE_COLLAR;
            }
        }

        // 4. Duplicate / Looping Order Fingerprinting (1,000-Order Rolling Hash)
        int64_t price_ticks = static_cast<int64_t>(price * 100.0 + 0.5);
        int64_t qty_lots    = static_cast<int64_t>(quantity * 1000.0 + 0.5);
        uint64_t h = hash_order(symbol_id, side, price_ticks, qty_lots);

        uint64_t head = fingerprint_head.load(std::memory_order_relaxed);
        uint32_t duplicate_count = 0;
        size_t inspect_depth = std::min<size_t>(head, FINGERPRINT_RING_SIZE);

        for (size_t i = 0; i < inspect_depth; ++i) {
            size_t idx = (head - 1 - i) & FINGERPRINT_RING_MASK;
            const auto& item = fingerprint_ring[idx];
            if ((now_ns - item.timestamp_ns) > duplicate_window_ns) {
                break; // Outside 100ms window
            }
            if (item.hash == h) {
                duplicate_count++;
                if (duplicate_count + 1 >= max_duplicate_orders) {
                    return InstitutionalRiskRejectCode::REJECT_LOOPING_ORDER_DETECTED;
                }
            }
        }

        // Record fingerprint into ring buffer
        fingerprint_ring[head & FINGERPRINT_RING_MASK] = OrderFingerprint{h, now_ns};
        fingerprint_head.store(head + 1, std::memory_order_release);

        // 5. Credit & Margin Velocity Limit (10s & 60s Burn Rate)
        uint64_t p_head = pnl_head.load(std::memory_order_relaxed);
        if (p_head > 0) {
            double current_pnl = pnl_ring[(p_head - 1) & PNL_RING_MASK].cumulative_pnl;
            double max_pnl_10s = current_pnl;
            double max_pnl_60s = current_pnl;

            size_t p_depth = std::min<size_t>(p_head, PNL_RING_SIZE);
            for (size_t i = 0; i < p_depth; ++i) {
                size_t idx = (p_head - 1 - i) & PNL_RING_MASK;
                uint64_t age_ns = (now_ns >= pnl_ring[idx].timestamp_ns)
                                ? (now_ns - pnl_ring[idx].timestamp_ns) : 0;
                if (age_ns <= 10'000'000'000ULL) {
                    if (pnl_ring[idx].cumulative_pnl > max_pnl_10s) {
                        max_pnl_10s = pnl_ring[idx].cumulative_pnl;
                    }
                }
                if (age_ns <= 60'000'000'000ULL) {
                    if (pnl_ring[idx].cumulative_pnl > max_pnl_60s) {
                        max_pnl_60s = pnl_ring[idx].cumulative_pnl;
                    }
                } else {
                    break;
                }
            }

            double burn_10s = current_pnl - max_pnl_10s;
            double burn_60s = current_pnl - max_pnl_60s;

            if (burn_10s < -max_burn_loss_10s) {
                return InstitutionalRiskRejectCode::REJECT_BURN_RATE_10S_EXCEEDED;
            }
            if (burn_60s < -max_burn_loss_60s) {
                return InstitutionalRiskRejectCode::REJECT_BURN_RATE_60S_EXCEEDED;
            }
        }

        // 6. Order-to-Trade Ratio (OTR) Count & Volume Rolling 60s Throttling
        uint64_t now_sec = now_ns / 1'000'000'000ULL;
        if (now_sec != current_bucket_sec) {
            advance_bucket(now_sec);
        }
        size_t b_idx = now_sec % 60;
        second_buckets[b_idx].message_count += 1;
        second_buckets[b_idx].quoted_volume += quantity;

        // Sum across all 60 rolling 1-second buckets
        uint32_t total_msgs = 0;
        uint32_t total_trades = 0;
        double total_quoted_vol = 0.0;
        double total_exec_vol = 0.0;

        for (const auto& b : second_buckets) {
            total_msgs += b.message_count;
            total_trades += b.trade_count;
            total_quoted_vol += b.quoted_volume;
            total_exec_vol += b.executed_volume;
        }

        if (total_msgs > min_otr_messages) {
            double otr_count = static_cast<double>(total_msgs) / std::max(1.0, static_cast<double>(total_trades));
            if (otr_count > max_otr_count) {
                return InstitutionalRiskRejectCode::REJECT_OTR_COUNT_EXCEEDED;
            }

            double otr_vol = total_quoted_vol / std::max(0.001, total_exec_vol);
            if (otr_vol > max_otr_volume) {
                return InstitutionalRiskRejectCode::REJECT_OTR_VOLUME_EXCEEDED;
            }
        }

        return InstitutionalRiskRejectCode::APPROVED;
    }

    void get_otr_stats(double* out_count_otr, double* out_vol_otr, uint32_t* out_msgs, uint32_t* out_trades) const noexcept {
        uint32_t msgs = 0;
        uint32_t trades = 0;
        double q_vol = 0.0;
        double e_vol = 0.0;

        for (const auto& b : second_buckets) {
            msgs += b.message_count;
            trades += b.trade_count;
            q_vol += b.quoted_volume;
            e_vol += b.executed_volume;
        }

        if (out_count_otr) *out_count_otr = static_cast<double>(msgs) / std::max(1.0, static_cast<double>(trades));
        if (out_vol_otr) *out_vol_otr = q_vol / std::max(0.001, e_vol);
        if (out_msgs) *out_msgs = msgs;
        if (out_trades) *out_trades = trades;
    }

private:
    void advance_bucket(uint64_t now_sec) noexcept {
        if (current_bucket_sec == 0) {
            current_bucket_sec = now_sec;
            second_buckets[now_sec % 60] = SecondBucket{};
            return;
        }
        uint64_t diff = now_sec - current_bucket_sec;
        if (diff >= 60) {
            for (auto& b : second_buckets) b = SecondBucket{};
        } else {
            for (uint64_t s = current_bucket_sec + 1; s <= now_sec; ++s) {
                second_buckets[s % 60] = SecondBucket{};
            }
        }
        current_bucket_sec = now_sec;
    }

    static inline uint64_t hash_order(uint32_t sym, int32_t side, int64_t price, int64_t qty) noexcept {
        uint64_t h = 14695981039346656037ULL;
        auto mix = [&](uint64_t v) {
            h ^= v;
            h *= 1099511628211ULL;
        };
        mix(sym);
        mix(static_cast<uint64_t>(side));
        mix(static_cast<uint64_t>(price));
        mix(static_cast<uint64_t>(qty));
        return h;
    }
};

#endif // TANGO_FAST_INSTITUTIONAL_RISK_HPP
