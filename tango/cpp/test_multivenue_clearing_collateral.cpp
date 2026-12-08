#include <iostream>
#include <cassert>
#include <cmath>
#include "fast_multivenue_clearing_collateral.hpp"

using namespace tango::collateral;

void test_cross_venue_legging_guard() {
    std::cout << "[CHECK 1] Verifying Cross-Venue Hedge Leg Atomicity & Emergency Scratch (<5ms SLA)...\n";
    CrossVenueLeggingGuard guard;

    // Intent 1: Leg A fills, Leg B rejected -> Trigger immediate scratch
    auto intent1 = guard.create_intent(101, 1, 1001, 2001, 1, 1.0, "BTC/USDT", "BTC-PERP");
    assert(CrossVenueLeggingGuard::is_matching_pair(intent1, "BTC/USDT", "BTC-PERP"));

    uint64_t t0 = 1'000'000'000ULL; // 1.0s
    guard.record_leg_a_fill(intent1, 1.0, 95000.0, t0);

    // Leg B rejected 500 us (0.5 ms) later
    uint64_t t1 = t0 + 500'000ULL;
    bool scratched = guard.evaluate_and_trigger_scratch(intent1, true, 0.0, 94990.0, t1);
    assert(scratched);
    assert(intent1.scratch_triggered);
    assert(intent1.scratched_qty == 1.0);
    assert(intent1.scratch_fill_price == 94990.0);
    assert(intent1.scratch_duration_us == 500); // 0.5 ms
    assert(intent1.scratch_duration_us <= 5000); // Meets < 5 ms SLA

    std::cout << "  -> Emergency scratch executed in " << (static_cast<double>(intent1.scratch_duration_us) / 1000.0)
              << " ms (SLA < 5.0 ms). Unhedged directional delta eliminated.\n";

    // Intent 2: Both legs fill cleanly -> No scratch
    auto intent2 = guard.create_intent(102, 1, 1002, 2002, 1, 1.0);
    guard.record_leg_a_fill(intent2, 1.0, 95000.0, t0);
    bool no_scratch = guard.evaluate_and_trigger_scratch(intent2, false, 1.0, 95000.0, t1);
    assert(!no_scratch);
    assert(!intent2.scratch_triggered);
    std::cout << "  -> Symmetrical fill confirmed; zero legging risk.\n";
}

void test_dynamic_liquidation_buffer() {
    std::cout << "[CHECK 2] Verifying Dynamic Margin Call & Liquidation Distance Buffer...\n";
    DynamicLiquidationBuffer buf;

    // Position: Long 2.0 BTC @ $95,000, Wallet: $10,000, MMR: 5%
    double p_liq = DynamicLiquidationBuffer::compute_liquidation_price(1, 95000.0, 2.0, 10000.0, 0.05);
    assert(p_liq > 90000.0 && p_liq < 95000.0);
    std::cout << "  -> Computed P_liq: $" << p_liq << "\n";

    // Mark price drops to $91,000 -> Liquidation distance < 15% safety floor
    auto assess = buf.evaluate_position_safety(1, 95000.0, 2.0, 91000.0, 10000.0, 0.05);
    assert(assess.safety_floor_breached);
    assert(assess.distance_to_liq_pct < 0.15);
    assert(assess.required_derisk_qty > 0.0);
    assert(assess.reduce_only_action == -1); // SELL to de-risk long

    std::cout << "  -> Safety floor breached (Distance: " << (assess.distance_to_liq_pct * 100.0) 
              << "% < 15%). Pre-emptive reduce-only IOC slice: " << assess.required_derisk_qty << " BTC.\n";
}

void test_funding_and_borrow_carry_accrual() {
    std::cout << "[CHECK 3] Verifying Funding Rate & Borrow-Cost Carry Accrual...\n";
    FundingAndBorrowCarryEngine engine;

    // Accrue 8-hour funding payment: Long 2 BTC @ $95k, Funding Rate: +0.01%
    engine.accrue_funding_payment(2.0, 95000.0, 0.0001); // $19.00
    // Accrue spot margin borrow interest: Borrowed $50k @ 0.002%/hr for 5 hours
    engine.accrue_borrow_interest(50000.0, 0.002, 5.0);   // $5.00
    // Record trading fees
    engine.record_fees(7.60);

    auto rep = engine.compute_net_economic_pnl(50.0);
    assert(rep.gross_trading_pnl == 50.0);
    assert(rep.cumulative_funding_paid == 19.0);
    assert(rep.cumulative_borrow_interest == 5.0);
    assert(rep.cumulative_fees == 7.60);
    assert(std::abs(rep.total_carry_costs - 31.60) < 1e-4);
    assert(std::abs(rep.net_economic_pnl - 18.40) < 1e-4);

    std::cout << "  -> Gross PnL: $" << rep.gross_trading_pnl 
              << " | Total Carry: -$" << rep.total_carry_costs 
              << " | Net Economic PnL: $" << rep.net_economic_pnl << "\n";
}

void test_wallet_transfer_guard() {
    std::cout << "[CHECK 4] Verifying Exchange Balance & Wallet Transfer Guard...\n";
    WalletTransferGuard guard(100'000.0);

    // Initial state
    auto a0 = guard.evaluate_drawdown();
    assert(a0.current_wallet_balance == 100'000.0);
    assert(a0.true_trading_drawdown_pct == 0.0);

    // 1. Trading profit of $2,500
    guard.record_trading_pnl_delta(2500.0, 0.0);
    auto a1 = guard.evaluate_drawdown();
    assert(a1.current_wallet_balance == 102'500.0);
    assert(a1.adjusted_peak_equity == 102'500.0);
    assert(a1.true_trading_drawdown_pct == 0.0);

    // 2. Treasury withdrawal of $30,000 (ACCOUNT_UPDATE balance delta)
    guard.process_capital_transfer(30'000.0, false);
    auto a2 = guard.evaluate_drawdown();
    assert(a2.current_wallet_balance == 72'500.0);
    assert(a2.adjusted_peak_equity == 72'500.0);
    // Invariant: Withdrawal must NOT trigger drawdown circuit breaker!
    assert(a2.true_trading_drawdown_pct == 0.0);
    std::cout << "  -> $30,000 withdrawal processed: Peak adjusted to $" << a2.adjusted_peak_equity 
              << " | Trading Drawdown: 0.0% (Circuit breaker NOT tripped).\n";

    // 3. Real trading loss of $1,450
    guard.record_trading_pnl_delta(-1450.0, 0.0);
    auto a3 = guard.evaluate_drawdown();
    assert(a3.current_wallet_balance == 71'050.0);
    assert(a3.true_trading_drawdown_pct > 0.019 && a3.true_trading_drawdown_pct < 0.021); // ~2.0% drawdown
    std::cout << "  -> Genuine trading loss of $1,450 correctly detected: " 
              << (a3.true_trading_drawdown_pct * 100.0) << "% drawdown.\n";
}

int main() noexcept {
    std::cout << "============================================================\n";
    std::cout << "TANGO MULTI-VENUE CLEARING & COLLATERAL ATOMICITY TEST      \n";
    std::cout << "============================================================\n";

    test_cross_venue_legging_guard();
    test_dynamic_liquidation_buffer();
    test_funding_and_borrow_carry_accrual();
    test_wallet_transfer_guard();

    std::cout << "============================================================\n";
    std::cout << "ALL MULTI-VENUE CLEARING & COLLATERAL ATOMICITY TESTS PASSED\n";
    std::cout << "============================================================\n";
    return 0;
}
