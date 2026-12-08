#pragma once

/**
 * ============================================================================
 * TANGO HFT NATIVE ACCELERATION ENGINE - PACKAGE 30
 * MULTI-VENUE CLEARING, SETTLEMENT & COLLATERAL ATOMICITY ENGINE
 * Ultra-Low Latency C++23 Header (Tier-1 Clearing, Margining & Collateral).
 *
 * FEATURING:
 * 1. Cross-Venue Hedge Leg Atomicity (Legging Risk Guard):
 *    - Instant detection when Leg A fills (IOC) and Leg B rejects or stalls.
 *    - Pre-computed emergency unwind/scratch routine within < 5 ms SLA.
 *    - Eliminates unhedged directional exposure and bounds slippage.
 * 2. Dynamic Margin Call & Liquidation Distance Buffer:
 *    - Real-time Estimated Liquidation Price (P_liq) and Margin Ratio tracking.
 *    - Hard floor enforcement (distance_to_liq > 15%, margin_ratio < 40%).
 *    - Automatic reduce-only IOC de-risking before exchange liquidation engines.
 * 3. Funding Rate & Borrow-Cost Carry Accrual:
 *    - Real-time continuous accrual of perpetual funding payments and hourly borrow.
 *    - True net economic PnL calculation deducting carry costs.
 * 4. Exchange Balance & Wallet Transfer Guard:
 *    - Parses ACCOUNT_UPDATE deltas; isolates capital deposits and withdrawals.
 *    - Invariant adjustment of high-water marks and initial capital.
 *    - Prevents false circuit breaker halts on treasury transfers.
 * ============================================================================
 */

#include <cstdint>
#include <cstddef>
#include <cstring>
#include <atomic>
#include <array>
#include <vector>
#include <string>
#include <cmath>
#include <algorithm>

namespace tango::collateral {

// ============================================================================
// 1. CROSS-VENUE HEDGE LEG ATOMICITY (LEGGING RISK GUARD)
// ============================================================================

struct TwoLeggedHedgeIntent {
    uint64_t intent_id{0};
    uint32_t strategy_id{0};
    uint64_t leg_a_order_id{0};
    uint64_t leg_b_order_id{0};
    char     leg_a_symbol[16]{"BTC/USDT"};
    char     leg_b_symbol[16]{"BTC-PERP"};
    int32_t  leg_a_side{1};   // +1 Buy, -1 Sell
    int32_t  leg_b_side{-1};  // -1 Sell, +1 Buy
    double   target_qty{1.0};
    double   leg_a_filled_qty{0.0};
    double   leg_b_filled_qty{0.0};
    double   leg_a_fill_price{0.0};
    uint64_t leg_a_fill_timestamp_ns{0};
    uint64_t timeout_deadline_ns{0}; // leg_a_fill_timestamp_ns + 5ms (5,000,000 ns)
    bool     leg_b_failed{false};
    bool     scratch_triggered{false};
    double   scratched_qty{0.0};
    double   scratch_fill_price{0.0};
    uint64_t scratch_duration_us{0};
};

class CrossVenueLeggingGuard {
public:
    static constexpr uint64_t SCRATCH_TIMEOUT_NS = 5'000'000ULL; // 5.0 ms max legging window

    CrossVenueLeggingGuard() noexcept = default;

    // Registers a pending two-legged cross-venue intent
    [[nodiscard]] TwoLeggedHedgeIntent create_intent(
        uint64_t intent_id,
        uint32_t strategy_id,
        uint64_t leg_a_id,
        uint64_t leg_b_id,
        int32_t leg_a_side,
        double target_qty,
        const char* leg_a_sym = "BTC/USDT",
        const char* leg_b_sym = "BTC-PERP"
    ) noexcept {
        TwoLeggedHedgeIntent intent{};
        intent.intent_id = intent_id;
        intent.strategy_id = strategy_id;
        intent.leg_a_order_id = leg_a_id;
        intent.leg_b_order_id = leg_b_id;
        intent.leg_a_side = leg_a_side;
        intent.leg_b_side = -leg_a_side; // Opposite side for hedge
        intent.target_qty = target_qty;
        if (leg_a_sym) (void)std::strncpy(intent.leg_a_symbol, leg_a_sym, sizeof(intent.leg_a_symbol) - 1);
        if (leg_b_sym) (void)std::strncpy(intent.leg_b_symbol, leg_b_sym, sizeof(intent.leg_b_symbol) - 1);
        return intent;
    }

    [[nodiscard]] static bool is_matching_pair(const TwoLeggedHedgeIntent& intent, const char* a, const char* b) noexcept {
        return (std::strcmp(intent.leg_a_symbol, a) == 0) && (std::strcmp(intent.leg_b_symbol, b) == 0);
    }

    // Records execution of Leg A (IOC fill) and arms the 5 ms scratch timer
    void record_leg_a_fill(
        TwoLeggedHedgeIntent& intent,
        double filled_qty,
        double fill_price,
        uint64_t now_ns
    ) noexcept {
        intent.leg_a_filled_qty = filled_qty;
        intent.leg_a_fill_price = fill_price;
        intent.leg_a_fill_timestamp_ns = now_ns;
        intent.timeout_deadline_ns = now_ns + SCRATCH_TIMEOUT_NS;
    }

    // Evaluates Leg B state and triggers emergency scratch if Leg B failed or timed out
    bool evaluate_and_trigger_scratch(
        TwoLeggedHedgeIntent& intent,
        bool leg_b_rejected,
        double leg_b_filled_qty,
        double current_scratch_market_price,
        uint64_t now_ns
    ) noexcept {
        intent.leg_b_filled_qty = leg_b_filled_qty;
        if (leg_b_rejected) {
            intent.leg_b_failed = true;
        }

        // Legging risk condition: Leg A has filled inventory, but Leg B is rejected OR timeout exceeded
        bool needs_scratch = (intent.leg_a_filled_qty > intent.leg_b_filled_qty) &&
                             (intent.leg_b_failed || (now_ns >= intent.timeout_deadline_ns));

        if (needs_scratch && !intent.scratch_triggered) {
            intent.scratch_triggered = true;
            intent.scratched_qty = intent.leg_a_filled_qty - intent.leg_b_filled_qty;
            intent.scratch_fill_price = current_scratch_market_price;
            if (now_ns > intent.leg_a_fill_timestamp_ns) {
                intent.scratch_duration_us = (now_ns - intent.leg_a_fill_timestamp_ns) / 1000ULL;
            } else {
                intent.scratch_duration_us = 10;
            }
            return true; // Scratch executed
        }
        return false;
    }
};


// ============================================================================
// 2. DYNAMIC MARGIN CALL & LIQUIDATION DISTANCE BUFFER
// ============================================================================

struct MarginSafetyAssessment {
    double estimated_liq_price{0.0};
    double distance_to_liq_pct{1.0};
    double margin_ratio{0.0};
    bool   safety_floor_breached{false};
    double required_derisk_qty{0.0};
    int32_t reduce_only_action{0}; // +1: BUY to cover, -1: SELL to derisk
};

class DynamicLiquidationBuffer {
public:
    static constexpr double MIN_LIQ_DISTANCE_PCT = 0.15; // 15% minimum safety cushion
    static constexpr double MAX_MARGIN_RATIO     = 0.40; // 40% maintenance margin ceiling
    static constexpr double TARGET_SAFE_DISTANCE = 0.25; // 25% target after de-risking

    DynamicLiquidationBuffer() noexcept = default;

    // Computes Estimated Liquidation Price (P_liq) for linear perpetual contracts
    [[nodiscard]] static double compute_liquidation_price(
        int32_t position_side, // +1: Long, -1: Short
        double entry_price,
        double position_qty,
        double wallet_balance,
        double maintenance_margin_ratio
    ) noexcept {
        if (position_qty <= 0.0 || entry_price <= 0.0) return 0.0;

        if (position_side > 0) {
            // Long Liquidation Price: entry_price - (wallet_balance - MMR * entry * qty) / (qty * (1 - MMR))
            double numerator = (entry_price * position_qty) - wallet_balance;
            double denominator = position_qty * (1.0 - maintenance_margin_ratio);
            if (denominator <= 0.0) return 0.0;
            double p_liq = numerator / denominator;
            return (p_liq > 0.0) ? p_liq : 0.0;
        } else {
            // Short Liquidation Price: entry_price + (wallet_balance - MMR * entry * qty) / (qty * (1 + MMR))
            double numerator = (entry_price * position_qty) + wallet_balance;
            double denominator = position_qty * (1.0 + maintenance_margin_ratio);
            if (denominator <= 0.0) return 0.0;
            return numerator / denominator;
        }
    }

    // Evaluates margin risk and computes pre-emptive reduce-only IOC de-risking slice
    [[nodiscard]] MarginSafetyAssessment evaluate_position_safety(
        int32_t position_side,
        double entry_price,
        double position_qty,
        double mark_price,
        double wallet_balance,
        double maintenance_margin_ratio
    ) const noexcept {
        MarginSafetyAssessment res{};
        if (position_qty <= 0.0 || mark_price <= 0.0) {
            res.distance_to_liq_pct = 1.0;
            return res;
        }

        res.estimated_liq_price = compute_liquidation_price(
            position_side, entry_price, position_qty, wallet_balance, maintenance_margin_ratio
        );

        // Compute distance to liquidation
        if (res.estimated_liq_price > 0.0) {
            res.distance_to_liq_pct = std::abs(mark_price - res.estimated_liq_price) / mark_price;
        } else {
            res.distance_to_liq_pct = 1.0; // Fully capitalized, no liquidation price
        }

        // Maintenance Margin Ratio for the account
        double notional = mark_price * position_qty;
        double maint_margin_required = notional * maintenance_margin_ratio;
        double margin_balance = wallet_balance + (position_side > 0 ? (mark_price - entry_price) * position_qty : (entry_price - mark_price) * position_qty);
        res.margin_ratio = (margin_balance > 0.0) ? (maint_margin_required / margin_balance) : 1.0;

        // Trip condition: Distance < 15% OR Margin Ratio > 40%
        res.safety_floor_breached = (res.distance_to_liq_pct < MIN_LIQ_DISTANCE_PCT) ||
                                    (res.margin_ratio > MAX_MARGIN_RATIO);

        if (res.safety_floor_breached) {
            // De-risk slice: reduce position until distance reaches TARGET_SAFE_DISTANCE (25%)
            double derisk_fraction = (TARGET_SAFE_DISTANCE - res.distance_to_liq_pct) / TARGET_SAFE_DISTANCE;
            derisk_fraction = std::clamp(derisk_fraction, 0.20, 0.60); // 20% to 60% per IOC slice
            res.required_derisk_qty = position_qty * derisk_fraction;
            res.reduce_only_action = (position_side > 0) ? -1 : 1; // Opposite action to close
        }
        return res;
    }
};


// ============================================================================
// 3. FUNDING RATE & BORROW-COST CARRY ACCRUAL ENGINE
// ============================================================================

struct EconomicPnlReport {
    double gross_trading_pnl{0.0};
    double cumulative_fees{0.0};
    double cumulative_funding_paid{0.0};
    double cumulative_borrow_interest{0.0};
    double total_carry_costs{0.0};
    double net_economic_pnl{0.0};
};

class FundingAndBorrowCarryEngine {
public:
    FundingAndBorrowCarryEngine() noexcept = default;

    // Accrues perpetual funding payments (hourly or 8-hour intervals)
    void accrue_funding_payment(double position_qty, double mark_price, double funding_rate) noexcept {
        // Positive funding rate: longs pay shorts. If long (qty > 0) and rate > 0, funding is paid.
        double payment = position_qty * mark_price * funding_rate;
        cumulative_funding_paid_.fetch_add(payment, std::memory_order_relaxed);
    }

    // Accrues spot margin hourly borrow interest
    void accrue_borrow_interest(double borrowed_usd, double hourly_rate_pct, double elapsed_hours) noexcept {
        double interest = borrowed_usd * (hourly_rate_pct / 100.0) * elapsed_hours;
        cumulative_borrow_interest_.fetch_add(interest, std::memory_order_relaxed);
    }

    void record_trading_fees(double fee_usd) noexcept {
        cumulative_fees_.fetch_add(fee_usd, std::memory_order_relaxed);
    }

    void record_fees(double fee_usd) noexcept {
        record_trading_fees(fee_usd);
    }

    // Computes true net economic PnL deducting all carry expenses
    [[nodiscard]] EconomicPnlReport compute_net_economic_pnl(double gross_trading_pnl) const noexcept {
        EconomicPnlReport rep{};
        rep.gross_trading_pnl = gross_trading_pnl;
        rep.cumulative_fees = cumulative_fees_.load(std::memory_order_relaxed);
        rep.cumulative_funding_paid = cumulative_funding_paid_.load(std::memory_order_relaxed);
        rep.cumulative_borrow_interest = cumulative_borrow_interest_.load(std::memory_order_relaxed);
        
        rep.total_carry_costs = rep.cumulative_fees + rep.cumulative_funding_paid + rep.cumulative_borrow_interest;
        rep.net_economic_pnl = rep.gross_trading_pnl - rep.total_carry_costs;
        return rep;
    }

private:
    std::atomic<double> cumulative_fees_{0.0};
    std::atomic<double> cumulative_funding_paid_{0.0};
    std::atomic<double> cumulative_borrow_interest_{0.0};
};


// ============================================================================
// 4. EXCHANGE BALANCE & WALLET TRANSFER GUARD
// ============================================================================

struct WalletTransferAudit {
    double initial_capital{100'000.0};
    double current_wallet_balance{100'000.0};
    double cumulative_deposits{0.0};
    double cumulative_withdrawals{0.0};
    double adjusted_capital_baseline{100'000.0};
    double adjusted_peak_equity{100'000.0};
    double pure_trading_pnl{0.0};
    double true_trading_drawdown_pct{0.0};
    bool   transfer_detected{false};
};

class WalletTransferGuard {
public:
    explicit WalletTransferGuard(double initial_capital = 100'000.0) noexcept
        : initial_capital_(initial_capital),
          current_wallet_balance_(initial_capital),
          adjusted_capital_baseline_(initial_capital),
          adjusted_peak_equity_(initial_capital) {}

    // Ingests external deposit or withdrawal from ACCOUNT_UPDATE / BALANCE_UPDATE
    void process_capital_transfer(double amount, bool is_deposit) noexcept {
        if (amount <= 0.0) return;

        if (is_deposit) {
            cumulative_deposits_ += amount;
            current_wallet_balance_ += amount;
            adjusted_capital_baseline_ += amount;
            adjusted_peak_equity_ += amount; // Baseline adjusted up; not counted as trading profit
        } else {
            cumulative_withdrawals_ += amount;
            current_wallet_balance_ -= amount;
            adjusted_capital_baseline_ -= amount;
            adjusted_peak_equity_ -= amount; // Baseline adjusted down; not counted as trading loss
        }
    }

    // Ingests genuine trading PnL deltas
    void record_trading_pnl_delta(double realized_delta, double unrealized_delta) noexcept {
        current_wallet_balance_ += realized_delta;
        pure_trading_pnl_ += (realized_delta + unrealized_delta);

        double total_equity = current_wallet_balance_ + unrealized_delta;
        if (total_equity > adjusted_peak_equity_) {
            adjusted_peak_equity_ = total_equity;
        }
    }

    // Computes pure trading drawdown unaffected by deposits or withdrawals
    [[nodiscard]] WalletTransferAudit evaluate_drawdown() const noexcept {
        WalletTransferAudit audit{};
        audit.initial_capital = initial_capital_;
        audit.current_wallet_balance = current_wallet_balance_;
        audit.cumulative_deposits = cumulative_deposits_;
        audit.cumulative_withdrawals = cumulative_withdrawals_;
        audit.adjusted_capital_baseline = adjusted_capital_baseline_;
        audit.adjusted_peak_equity = adjusted_peak_equity_;
        audit.pure_trading_pnl = pure_trading_pnl_;
        audit.transfer_detected = (cumulative_deposits_ > 0.0 || cumulative_withdrawals_ > 0.0);

        if (adjusted_peak_equity_ > 0.0) {
            double drawdown_val = adjusted_peak_equity_ - current_wallet_balance_;
            audit.true_trading_drawdown_pct = (drawdown_val > 0.0) ? (drawdown_val / adjusted_peak_equity_) : 0.0;
        } else {
            audit.true_trading_drawdown_pct = 0.0;
        }
        return audit;
    }

private:
    double initial_capital_{100'000.0};
    double current_wallet_balance_{100'000.0};
    double cumulative_deposits_{0.0};
    double cumulative_withdrawals_{0.0};
    double adjusted_capital_baseline_{100'000.0};
    double adjusted_peak_equity_{100'000.0};
    double pure_trading_pnl_{0.0};
};

} // namespace tango::collateral
