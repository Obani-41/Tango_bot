#pragma once

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 39
 * MULTI-SYMBOL PORTFOLIO, MARGIN & PNL ACCOUNTING ENGINE
 * Ultra-Low Latency C++23 Header (Tier-1 Portfolio Risk, Margin & PnL Accounting).
 *
 * FEATURING:
 * 1. Cross-Symbol Exposure & Correlation Cap:
 *    - Enforces portfolio-wide MAX_TOTAL_GROSS_NOTIONAL across up to 32 symbols simultaneously.
 *    - Enforces Correlation Bucket Caps (e.g. CRYPTO_L1_BETA: BTC, ETH, SOL, AVAX)
 *      so simultaneous signals cannot exceed 100% of intended portfolio leverage.
 * 2. Unrealized PnL Mark-Price vs. Last-Price Divergence:
 *    - Evaluates perpetual futures liquidation distance and margin ratio strictly from Mark Price.
 *    - Detects volatile outlier wicks on Last Traded Price (LTP) and suppresses false panic liquidations.
 * 3. Partial-Fill Fee & Average Entry Price (VWAP) Calculus:
 *    - Updates avg_entry_price and realized_pnl incrementally with 1e-12 precision.
 *    - Matches exchange /positionRisk entryPrice across multi-step partial fills with mixed maker/taker fees.
 * 4. Zero-Position State Reset (Flat Cleanliness):
 *    - Instant net position reaches 0 (|net_qty| < 1e-11 or net_lots == 0), resets avg_entry_price = 0,
 *      unrealized_pnl = 0, and hold_duration_ns = 0, eliminating floating-point dust (1e-16).
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <cmath>
#include <array>
#include <string_view>
#include <algorithm>
#include <limits>

namespace tango::portfolio_accounting {

// Exact floating-point dust threshold (1e-11)
inline constexpr double DUST_EPSILON = 1e-11;
inline constexpr double PRECISION_TOLERANCE = 1e-12;
inline constexpr size_t MAX_PORTFOLIO_SYMBOLS = 32;
inline constexpr size_t MAX_CORRELATION_BUCKETS = 8;

// ============================================================================
// 1. CROSS-SYMBOL EXPOSURE & CORRELATION CAP
// ============================================================================

enum class CorrelationBucket : uint8_t {
    UNCORRELATED = 0,
    CRYPTO_L1_BETA = 1,       // BTC, ETH, SOL, AVAX, NEAR, ADA
    CRYPTO_MEME_BETA = 2,     // DOGE, 1000PEPE, SHIB, FLOKI
    CRYPTO_DEFI = 3,          // UNI, AAVE, MKR, LINK
    SYNTHETICS_VOL = 4,       // STEP_INDEX, BOOM_1000, R_75
    FOREX_METALS = 5          // EURUSD, USDJPY, XAUUSD
};

enum class PortfolioRiskRejectCode : int8_t {
    APPROVED = 0,
    REJECT_PORTFOLIO_GROSS_NOTIONAL_EXCEEDED = 1,
    REJECT_CORRELATION_BUCKET_CAP_EXCEEDED = 2,
    REJECT_INVALID_PRICE_OR_QTY = 3,
    REJECT_MAX_SYMBOL_CAPACITY_REACHED = 4,
    REJECT_EQUITY_ZERO_OR_NEGATIVE = 5,
    REJECT_SYMBOL_NOT_FOUND = 6
};

struct SymbolPositionConfig {
    char symbol[16]{};
    uint32_t bucket_id{0};
    double position_qty{0.0}; // Signed (+ Long, - Short)
    double mark_price{0.0};
    double max_symbol_leverage{10.0};
};

struct PortfolioRiskResult {
    PortfolioRiskRejectCode code{PortfolioRiskRejectCode::APPROVED};
    bool is_approved{true};
    double current_total_gross_notional{0.0};
    double proposed_total_gross_notional{0.0};
    double max_total_gross_notional{0.0};
    double current_bucket_gross_notional{0.0};
    double proposed_bucket_gross_notional{0.0};
    double max_bucket_gross_notional{0.0};
    double max_allowed_order_qty{0.0};
    char diagnostic[256]{};
};

class MultiSymbolPortfolioRiskGate {
private:
    double account_equity_{0.0};
    double max_portfolio_leverage_{1.0}; // Default 1.0 = 100% leverage cap
    std::array<double, MAX_CORRELATION_BUCKETS> bucket_max_leverage_{};
    std::array<SymbolPositionConfig, MAX_PORTFOLIO_SYMBOLS> symbols_{};
    size_t symbol_count_{0};

public:
    MultiSymbolPortfolioRiskGate() noexcept {
        bucket_max_leverage_.fill(1.0); // Default 1.0x leverage per bucket
    }

    void configure_limits(double account_equity, double max_portfolio_leverage) noexcept {
        account_equity_ = (account_equity > 0.0) ? account_equity : 0.0;
        max_portfolio_leverage_ = (max_portfolio_leverage > 0.0) ? max_portfolio_leverage : 1.0;
    }

    void set_bucket_leverage_cap(uint32_t bucket_id, double max_bucket_leverage) noexcept {
        if (bucket_id < MAX_CORRELATION_BUCKETS) {
            bucket_max_leverage_[bucket_id] = (max_bucket_leverage > 0.0) ? max_bucket_leverage : 1.0;
        }
    }

    bool register_or_update_symbol(
        const char* symbol, uint32_t bucket_id, double position_qty, double mark_price, double max_symbol_leverage = 10.0
    ) noexcept {
        if (!symbol || mark_price <= 0.0) return false;

        for (size_t i = 0; i < symbol_count_; ++i) {
            if (std::strncmp(symbols_[i].symbol, symbol, 15) == 0) {
                symbols_[i].bucket_id = bucket_id;
                symbols_[i].position_qty = position_qty;
                symbols_[i].mark_price = mark_price;
                symbols_[i].max_symbol_leverage = (max_symbol_leverage > 0.0) ? max_symbol_leverage : 10.0;
                return true;
            }
        }

        if (symbol_count_ >= MAX_PORTFOLIO_SYMBOLS) return false;

        std::strncpy(symbols_[symbol_count_].symbol, symbol, 15);
        symbols_[symbol_count_].symbol[15] = '\0';
        symbols_[symbol_count_].bucket_id = bucket_id;
        symbols_[symbol_count_].position_qty = position_qty;
        symbols_[symbol_count_].mark_price = mark_price;
        symbols_[symbol_count_].max_symbol_leverage = (max_symbol_leverage > 0.0) ? max_symbol_leverage : 10.0;
        symbol_count_++;
        return true;
    }

    [[nodiscard]] PortfolioRiskResult evaluate_order(
        const char* symbol, int32_t side, double order_qty, double order_price
    ) const noexcept {
        PortfolioRiskResult result{};

        if (account_equity_ <= 0.0) {
            result.code = PortfolioRiskRejectCode::REJECT_EQUITY_ZERO_OR_NEGATIVE;
            result.is_approved = false;
            (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                                "Equity <= 0 (equity=%.2f)", account_equity_);
            return result;
        }

        if (order_qty <= 0.0 || order_price <= 0.0 || (side != 1 && side != -1)) {
            result.code = PortfolioRiskRejectCode::REJECT_INVALID_PRICE_OR_QTY;
            result.is_approved = false;
            (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                                "Invalid price/qty/side (price=%.4f, qty=%.6f, side=%d)",
                                order_price, order_qty, side);
            return result;
        }

        int target_idx = -1;
        for (size_t i = 0; i < symbol_count_; ++i) {
            if (std::strncmp(symbols_[i].symbol, symbol, 15) == 0) {
                target_idx = static_cast<int>(i);
                break;
            }
        }

        if (target_idx < 0) {
            result.code = PortfolioRiskRejectCode::REJECT_SYMBOL_NOT_FOUND;
            result.is_approved = false;
            (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                                "Symbol %s not found in risk register", symbol);
            return result;
        }

        const auto& target_sym = symbols_[static_cast<size_t>(target_idx)];
        uint32_t target_bucket = target_sym.bucket_id;
        double effective_mark = (target_sym.mark_price > 0.0) ? target_sym.mark_price : order_price;

        // 1. Calculate Current Portfolio Gross Notional and Bucket Gross Notional
        double current_total_gross = 0.0;
        double current_bucket_gross = 0.0;
        for (size_t i = 0; i < symbol_count_; ++i) {
            double notional = std::abs(symbols_[i].position_qty) * symbols_[i].mark_price;
            current_total_gross += notional;
            if (symbols_[i].bucket_id == target_bucket) {
                current_bucket_gross += notional;
            }
        }

        result.current_total_gross_notional = current_total_gross;
        result.current_bucket_gross_notional = current_bucket_gross;

        double max_total_gross = account_equity_ * max_portfolio_leverage_;
        double max_bucket_leverage = (target_bucket < MAX_CORRELATION_BUCKETS)
            ? bucket_max_leverage_[target_bucket] : 1.0;
        double max_bucket_gross = account_equity_ * max_bucket_leverage;

        result.max_total_gross_notional = max_total_gross;
        result.max_bucket_gross_notional = max_bucket_gross;

        // 2. Calculate Proposed New Position for Target Symbol
        double current_pos = target_sym.position_qty;
        double delta_pos = (side > 0) ? order_qty : -order_qty;
        double proposed_pos = current_pos + delta_pos;

        double current_target_notional = std::abs(current_pos) * effective_mark;
        double proposed_target_notional = std::abs(proposed_pos) * effective_mark;

        double proposed_total_gross = (current_total_gross - current_target_notional) + proposed_target_notional;
        double proposed_bucket_gross = (current_bucket_gross - current_target_notional) + proposed_target_notional;

        result.proposed_total_gross_notional = proposed_total_gross;
        result.proposed_bucket_gross_notional = proposed_bucket_gross;

        // 2b. Symbol Leverage Cap Check
        double max_symbol_gross = account_equity_ * target_sym.max_symbol_leverage;
        if (proposed_target_notional > max_symbol_gross + 1e-6) {
            result.code = PortfolioRiskRejectCode::REJECT_PORTFOLIO_GROSS_NOTIONAL_EXCEEDED;
            result.is_approved = false;
            double rem_sym_cap = std::max(0.0, max_symbol_gross);
            result.max_allowed_order_qty = rem_sym_cap / effective_mark;
            (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                                "Symbol %s max notional breached: proposed=%.2f > max=%.2f (allowed_qty=%.6f)",
                                symbol, proposed_target_notional, max_symbol_gross, result.max_allowed_order_qty);
            return result;
        }

        // 3. Correlation Bucket Cap Check
        if (proposed_bucket_gross > max_bucket_gross + 1e-6) {
            result.code = PortfolioRiskRejectCode::REJECT_CORRELATION_BUCKET_CAP_EXCEEDED;
            result.is_approved = false;

            // Compute allowed qty that exactly fills the remaining bucket capacity
            double other_bucket_notional = current_bucket_gross - current_target_notional;
            double rem_bucket_cap = std::max(0.0, max_bucket_gross - other_bucket_notional);
            result.max_allowed_order_qty = rem_bucket_cap / effective_mark;

            (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                                "Bucket %u cap breached: proposed=%.2f > max=%.2f (allowed_qty=%.6f)",
                                target_bucket, proposed_bucket_gross, max_bucket_gross, result.max_allowed_order_qty);
            return result;
        }

        // 4. Portfolio-Wide Total Gross Notional (Leverage Cap) Check
        if (proposed_total_gross > max_total_gross + 1e-6) {
            result.code = PortfolioRiskRejectCode::REJECT_PORTFOLIO_GROSS_NOTIONAL_EXCEEDED;
            result.is_approved = false;

            double other_total_notional = current_total_gross - current_target_notional;
            double rem_total_cap = std::max(0.0, max_total_gross - other_total_notional);
            result.max_allowed_order_qty = rem_total_cap / effective_mark;

            (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                                "Portfolio gross notional breached: proposed=%.2f > max=%.2f (allowed_qty=%.6f)",
                                proposed_total_gross, max_total_gross, result.max_allowed_order_qty);
            return result;
        }

        result.code = PortfolioRiskRejectCode::APPROVED;
        result.is_approved = true;
        result.max_allowed_order_qty = order_qty;
        (void)std::snprintf(result.diagnostic, sizeof(result.diagnostic),
                            "APPROVED: total_notional=%.2f/%.2f, bucket_notional=%.2f/%.2f",
                            proposed_total_gross, max_total_gross, proposed_bucket_gross, max_bucket_gross);
        return result;
    }
};

// ============================================================================
// 2. UNREALIZED PNL MARK-PRICE VS. LAST-PRICE DIVERGENCE & LIQUIDATION GUARD
// ============================================================================

enum class MarkRiskAction : uint8_t {
    ACTION_SAFE = 0,
    ACTION_WARNING_DIVERGENCE = 1,
    ACTION_DERISK_REDUCE_ONLY = 2,
    ACTION_PANIC_LIQUIDATION_BREACH = 3
};

struct MarkPriceRiskMetrics {
    MarkRiskAction action{MarkRiskAction::ACTION_SAFE};
    double mark_price{0.0};
    double last_price{0.0};
    double basis_divergence_bps{0.0};
    double p_liq{0.0};
    double distance_to_liq_mark_pct{0.0};
    double distance_to_liq_ltp_pct{0.0};
    double unrealized_pnl_mark{0.0};
    double unrealized_pnl_ltp{0.0};
    double margin_ratio_mark{0.0};
    double margin_ratio_ltp{0.0};
    bool is_outlier_wick_detected{false};
    bool panic_liquidation_suppressed{false};
    char diagnostic[256]{};
};

class PerpetualMarkPriceRiskEngine {
public:
    [[nodiscard]] static double compute_liquidation_price(
        int32_t position_side, double entry_price, double position_qty,
        double wallet_balance, double maintenance_margin_ratio
    ) noexcept {
        if (position_qty <= 0.0 || entry_price <= 0.0) return 0.0;

        if (position_side > 0) {
            // Long: P_liq = (entry * qty - wallet_balance) / (qty * (1.0 - MMR))
            double num = (entry_price * position_qty) - wallet_balance;
            double den = position_qty * (1.0 - maintenance_margin_ratio);
            if (den <= 0.0) return 0.0;
            double p_liq = num / den;
            return (p_liq > 0.0) ? p_liq : 0.0;
        } else {
            // Short: P_liq = (entry * qty + wallet_balance) / (qty * (1.0 + MMR))
            double num = (entry_price * position_qty) + wallet_balance;
            double den = position_qty * (1.0 + maintenance_margin_ratio);
            if (den <= 0.0) return 0.0;
            return num / den;
        }
    }

    [[nodiscard]] static MarkPriceRiskMetrics evaluate_perpetual_risk(
        int32_t position_side, double entry_price, double position_qty,
        double mark_price, double last_price, double wallet_balance,
        double mmr, double max_divergence_threshold_bps
    ) noexcept {
        MarkPriceRiskMetrics metrics{};
        metrics.mark_price = mark_price;
        metrics.last_price = last_price;

        if (position_qty <= 0.0 || mark_price <= 0.0 || last_price <= 0.0) {
            metrics.action = MarkRiskAction::ACTION_SAFE;
            metrics.distance_to_liq_mark_pct = 1.0;
            metrics.distance_to_liq_ltp_pct = 1.0;
            (void)std::snprintf(metrics.diagnostic, sizeof(metrics.diagnostic), "Flat or zero position");
            return metrics;
        }

        // 1. Liquidation Price (Determined by exchange specification against Mark Price)
        metrics.p_liq = compute_liquidation_price(
            position_side, entry_price, position_qty, wallet_balance, mmr
        );

        // 2. Liquidation Distances
        if (metrics.p_liq > 0.0) {
            metrics.distance_to_liq_mark_pct = std::abs(mark_price - metrics.p_liq) / mark_price;
            metrics.distance_to_liq_ltp_pct = std::abs(last_price - metrics.p_liq) / last_price;
        } else {
            metrics.distance_to_liq_mark_pct = 1.0;
            metrics.distance_to_liq_ltp_pct = 1.0;
        }

        // 3. Unrealized PnL Calculation
        if (position_side > 0) {
            metrics.unrealized_pnl_mark = position_qty * (mark_price - entry_price);
            metrics.unrealized_pnl_ltp = position_qty * (last_price - entry_price);
        } else {
            metrics.unrealized_pnl_mark = position_qty * (entry_price - mark_price);
            metrics.unrealized_pnl_ltp = position_qty * (entry_price - last_price);
        }

        // 4. Margin Ratio Calculation
        double maint_margin_required = mark_price * position_qty * mmr;
        double margin_bal_mark = wallet_balance + metrics.unrealized_pnl_mark;
        double margin_bal_ltp = wallet_balance + metrics.unrealized_pnl_ltp;

        metrics.margin_ratio_mark = (margin_bal_mark > 0.0)
            ? (maint_margin_required / margin_bal_mark) : 1.0;
        metrics.margin_ratio_ltp = (margin_bal_ltp > 0.0)
            ? (maint_margin_required / margin_bal_ltp) : 1.0;

        // 5. Basis Divergence Detection (Mark vs LTP)
        metrics.basis_divergence_bps = (std::abs(last_price - mark_price) / mark_price) * 10000.0;
        metrics.is_outlier_wick_detected = (metrics.basis_divergence_bps >= max_divergence_threshold_bps);

        // 6. False Panic Liquidation Suppression Guard
        // Check if LTP crosses liquidation boundary (or wipes margin balance)
        bool ltp_in_liquidation = false;
        if (position_side > 0) {
            ltp_in_liquidation = (last_price <= metrics.p_liq) || (metrics.margin_ratio_ltp >= 1.0);
        } else {
            ltp_in_liquidation = (last_price >= metrics.p_liq) || (metrics.margin_ratio_ltp >= 1.0);
        }

        bool mark_is_safe = (metrics.margin_ratio_mark < 0.85) && (metrics.distance_to_liq_mark_pct > 0.10);

        if (ltp_in_liquidation && mark_is_safe) {
            // CRITICAL GUARD: Outlier wick on LTP would have triggered liquidation!
            // Mark price is safe, so panic liquidation is strictly SUPPRESSED.
            metrics.panic_liquidation_suppressed = true;
            metrics.action = MarkRiskAction::ACTION_WARNING_DIVERGENCE;
            (void)std::snprintf(metrics.diagnostic, sizeof(metrics.diagnostic),
                                "OUTLIER WICK DETECTED: LTP=%.2f crossed liq P_liq=%.2f (div=%.1fbps). "
                                "Panic liquidation SUPPRESSED; Mark=%.2f is safe (dist=%.2f%%)",
                                last_price, metrics.p_liq, metrics.basis_divergence_bps,
                                mark_price, metrics.distance_to_liq_mark_pct * 100.0);
            return metrics;
        }

        // 7. Legitimate Mark Price Risk Actions
        if (metrics.margin_ratio_mark >= 1.0 || (position_side > 0 && mark_price <= metrics.p_liq) ||
            (position_side < 0 && mark_price >= metrics.p_liq)) {
            metrics.action = MarkRiskAction::ACTION_PANIC_LIQUIDATION_BREACH;
            (void)std::snprintf(metrics.diagnostic, sizeof(metrics.diagnostic),
                                "MARK LIQUIDATION BREACH: Mark=%.2f breached P_liq=%.2f (margin_ratio=%.2f)",
                                mark_price, metrics.p_liq, metrics.margin_ratio_mark);
        } else if (metrics.margin_ratio_mark >= 0.70 || metrics.distance_to_liq_mark_pct < 0.15) {
            metrics.action = MarkRiskAction::ACTION_DERISK_REDUCE_ONLY;
            (void)std::snprintf(metrics.diagnostic, sizeof(metrics.diagnostic),
                                "MARK DERISK REQUIRED: Mark=%.2f (margin_ratio=%.2f, dist=%.2f%%)",
                                mark_price, metrics.margin_ratio_mark, metrics.distance_to_liq_mark_pct * 100.0);
        } else if (metrics.is_outlier_wick_detected) {
            metrics.action = MarkRiskAction::ACTION_WARNING_DIVERGENCE;
            (void)std::snprintf(metrics.diagnostic, sizeof(metrics.diagnostic),
                                "DIVERGENCE WARNING: Mark=%.2f vs LTP=%.2f (div=%.1fbps)",
                                mark_price, last_price, metrics.basis_divergence_bps);
        } else {
            metrics.action = MarkRiskAction::ACTION_SAFE;
            (void)std::snprintf(metrics.diagnostic, sizeof(metrics.diagnostic),
                                "SAFE: Mark=%.2f (dist=%.2f%%, margin_ratio=%.2f)",
                                mark_price, metrics.distance_to_liq_mark_pct * 100.0, metrics.margin_ratio_mark);
        }

        return metrics;
    }
};

// ============================================================================
// 3. PARTIAL-FILL FEE & AVERAGE ENTRY PRICE (VWAP) CALCULUS
// 4. ZERO-POSITION STATE RESET (FLAT CLEANLINESS)
// ============================================================================

struct PositionLedgerState {
    double net_qty{0.0};                 // Signed net quantity (+ Long, - Short)
    int64_t net_lots{0};                 // Integer discrete lot counter (e.g. 1 lot = 1e-8)
    double avg_entry_price{0.0};         // Incremental VWAP entry price
    double gross_notional{0.0};          // |net_qty| * avg_entry_price
    double cumulative_realized_pnl{0.0}; // Gross realized PnL from closed portions
    double cumulative_fees{0.0};         // Total transaction fees paid
    double cumulative_maker_fees{0.0};   // Maker rebate/fee breakdown
    double cumulative_taker_fees{0.0};   // Taker fee breakdown
    double net_realized_pnl{0.0};        // cumulative_realized_pnl - cumulative_fees
    uint32_t fill_count{0};
    uint64_t open_timestamp_ns{0};
    uint64_t last_fill_timestamp_ns{0};
    uint64_t hold_duration_ns{0};
    bool is_flat{true};
    char diagnostic[256]{};
};

class PositionVwapLedger {
private:
    double lot_size_{1e-8}; // Discrete scaling factor for integer lot validation
    PositionLedgerState state_{};

public:
    explicit PositionVwapLedger(double lot_size = 1e-8) noexcept
        : lot_size_((lot_size > 0.0) ? lot_size : 1e-8) {
        state_.is_flat = true;
    }

    [[nodiscard]] const PositionLedgerState& state() const noexcept {
        return state_;
    }

    void reset() noexcept {
        state_ = PositionLedgerState{};
        state_.is_flat = true;
    }

    /**
     * Executes the zero-position state reset:
     * When net_qty drops within DUST_EPSILON (1e-11) or net_lots == 0,
     * resets avg_entry_price = 0, unrealized_pnl = 0, hold_duration_ns = 0,
     * eliminating residual 1e-16 floating point dust.
     */
    void reset_if_flat() noexcept {
        if (std::abs(state_.net_qty) <= DUST_EPSILON || state_.net_lots == 0) {
            state_.net_qty = 0.0;
            state_.net_lots = 0;
            state_.avg_entry_price = 0.0;
            state_.gross_notional = 0.0;
            state_.open_timestamp_ns = 0;
            state_.hold_duration_ns = 0;
            state_.is_flat = true;
        }
    }

    /**
     * Ingests a partial fill and updates VWAP entry price and realized PnL.
     * Fill Side: +1 for Buy, -1 for Sell.
     * Fee Rate: signed, e.g. -0.0001 (Maker rebate) or +0.0004 (Taker fee).
     */
    bool record_fill(
        int32_t fill_side, double fill_qty, double fill_price,
        double fee_rate, bool is_maker, uint64_t timestamp_ns
    ) noexcept {
        if (fill_qty <= 0.0 || fill_price <= 0.0 || (fill_side != 1 && fill_side != -1)) {
            (void)std::snprintf(state_.diagnostic, sizeof(state_.diagnostic),
                                "Invalid fill parameters (qty=%.6f, price=%.4f, side=%d)",
                                fill_qty, fill_price, fill_side);
            return false;
        }

        state_.fill_count++;
        state_.last_fill_timestamp_ns = timestamp_ns;

        // 1. Fee Calculus
        double fill_notional = fill_qty * fill_price;
        double fill_fee = fill_notional * fee_rate;
        state_.cumulative_fees += fill_fee;
        if (is_maker) {
            state_.cumulative_maker_fees += fill_fee;
        } else {
            state_.cumulative_taker_fees += fill_fee;
        }

        // Discrete fill lots
        int64_t fill_lots = static_cast<int64_t>(std::round(fill_qty / lot_size_));

        // 2. Position Scaling Calculus
        if (state_.is_flat || std::abs(state_.net_qty) <= DUST_EPSILON) {
            // Opening from FLAT
            state_.net_qty = (fill_side > 0) ? fill_qty : -fill_qty;
            state_.net_lots = (fill_side > 0) ? fill_lots : -fill_lots;
            state_.avg_entry_price = fill_price;
            state_.gross_notional = fill_notional;
            state_.open_timestamp_ns = timestamp_ns;
            state_.hold_duration_ns = 0;
            state_.is_flat = false;
        } else {
            // Already have an active position
            int32_t current_dir = (state_.net_qty > 0.0) ? 1 : -1;
            double current_abs_qty = std::abs(state_.net_qty);

            if (current_dir == fill_side) {
                // INCREASING POSITION (Scale-in):
                // avg_entry_price is updated via incremental VWAP
                double prev_notional = current_abs_qty * state_.avg_entry_price;
                double new_total_qty = current_abs_qty + fill_qty;
                double new_avg_entry = (prev_notional + fill_notional) / new_total_qty;

                state_.avg_entry_price = new_avg_entry;
                state_.net_qty = (current_dir > 0) ? new_total_qty : -new_total_qty;
                state_.net_lots += (fill_side > 0) ? fill_lots : -fill_lots;
                state_.gross_notional = new_total_qty * new_avg_entry;
                state_.hold_duration_ns = timestamp_ns - state_.open_timestamp_ns;
                state_.is_flat = false;
                // Note: Realized PnL is unchanged when scaling into a position
            } else {
                // DECREASING POSITION (Scale-out / Partial Close):
                // avg_entry_price remains UNCHANGED for the remaining portion
                double closed_qty = std::min(current_abs_qty, fill_qty);
                int64_t closed_lots = std::min(std::abs(state_.net_lots), fill_lots);

                // Realized PnL on closed portion
                double pnl_per_unit = (current_dir > 0)
                    ? (fill_price - state_.avg_entry_price)
                    : (state_.avg_entry_price - fill_price);
                double realized_delta = closed_qty * pnl_per_unit;
                state_.cumulative_realized_pnl += realized_delta;

                double remaining_qty = current_abs_qty - closed_qty;
                int64_t remaining_lots = std::abs(state_.net_lots) - closed_lots;

                if (remaining_qty <= DUST_EPSILON || remaining_lots == 0) {
                    // Position fully closed to flat (or flipped)
                    if (fill_qty > current_abs_qty + DUST_EPSILON) {
                        // Position FLIPPED to opposite side
                        double flipped_qty = fill_qty - current_abs_qty;
                        int64_t flipped_lots = fill_lots - std::abs(state_.net_lots);
                        state_.net_qty = (fill_side > 0) ? flipped_qty : -flipped_qty;
                        state_.net_lots = (fill_side > 0) ? flipped_lots : -flipped_lots;
                        state_.avg_entry_price = fill_price;
                        state_.gross_notional = flipped_qty * fill_price;
                        state_.open_timestamp_ns = timestamp_ns;
                        state_.hold_duration_ns = 0;
                        state_.is_flat = false;
                    } else {
                        // Position EXACTLY FLAT -> Clean State Reset
                        state_.net_qty = 0.0;
                        state_.net_lots = 0;
                        state_.avg_entry_price = 0.0;
                        state_.gross_notional = 0.0;
                        state_.hold_duration_ns = timestamp_ns - state_.open_timestamp_ns;
                        state_.open_timestamp_ns = 0;
                        state_.is_flat = true;
                    }
                } else {
                    // PARTIALLY CLOSED:
                    // Invariant: avg_entry_price strictly persists!
                    state_.net_qty = (current_dir > 0) ? remaining_qty : -remaining_qty;
                    state_.net_lots = (current_dir > 0) ? remaining_lots : -remaining_lots;
                    state_.gross_notional = remaining_qty * state_.avg_entry_price;
                    state_.hold_duration_ns = timestamp_ns - state_.open_timestamp_ns;
                    state_.is_flat = false;
                }
            }
        }

        // Net Realized PnL = Realized Gross PnL - Total Fees
        state_.net_realized_pnl = state_.cumulative_realized_pnl - state_.cumulative_fees;

        // Perform zero-position cleanliness check to eliminate any residual 1e-16 dust
        reset_if_flat();

        (void)std::snprintf(state_.diagnostic, sizeof(state_.diagnostic),
                            "Fill #%u: net_qty=%.8f, avg_entry=%.6f, rPnL=%.4f, fees=%.4f, flat=%d",
                            state_.fill_count, state_.net_qty, state_.avg_entry_price,
                            state_.cumulative_realized_pnl, state_.cumulative_fees, state_.is_flat ? 1 : 0);
        return true;
    }
};

} // namespace tango::portfolio_accounting
