#include "fast_portfolio_margin_accounting.hpp"
#include <iostream>
#include <cassert>
#include <cmath>
#include <cstring>

using namespace tango::portfolio_accounting;

static void test_multi_symbol_exposure_and_correlation_cap() {
    std::cout << "[TEST 1] Multi-Symbol Exposure & Correlation Cap (8 Symbols)...\n";

    MultiSymbolPortfolioRiskGate gate;
    // Account equity: $1,000. Max leverage: 2.0x (Max gross notional = $2,000.00)
    gate.configure_limits(1000.0, 2.0);

    // Set correlation bucket caps:
    // Bucket 1 (CRYPTO_L1_BETA): max 1.0x leverage ($1,000.00 max notional)
    // Bucket 2 (CRYPTO_MEME_BETA): max 0.5x leverage ($500.00 max notional)
    // Bucket 3 (CRYPTO_DEFI): max 0.5x leverage ($500.00 max notional)
    gate.set_bucket_leverage_cap(static_cast<uint32_t>(CorrelationBucket::CRYPTO_L1_BETA), 1.0);
    gate.set_bucket_leverage_cap(static_cast<uint32_t>(CorrelationBucket::CRYPTO_MEME_BETA), 0.5);
    gate.set_bucket_leverage_cap(static_cast<uint32_t>(CorrelationBucket::CRYPTO_DEFI), 0.5);

    // Register 8 symbols across buckets:
    // L1 bucket: BTC, ETH, SOL, AVAX
    gate.register_or_update_symbol("BTCUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_L1_BETA), 0.005, 60000.0); // $300
    gate.register_or_update_symbol("ETHUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_L1_BETA), 0.100, 3000.0);  // $300
    gate.register_or_update_symbol("SOLUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_L1_BETA), 1.500, 150.0);   // $225
    gate.register_or_update_symbol("AVAXUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_L1_BETA), 0.0, 25.0);     // $0
    // Current L1 gross notional = 300 + 300 + 225 = $825.00

    // Meme bucket: DOGE, 1000PEPE
    gate.register_or_update_symbol("DOGEUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_MEME_BETA), 0.0, 0.15);
    gate.register_or_update_symbol("1000PEPEUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_MEME_BETA), 0.0, 0.010);

    // DeFi bucket: UNI, LINK
    gate.register_or_update_symbol("UNIUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_DEFI), 0.0, 10.0);
    gate.register_or_update_symbol("LINKUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_DEFI), 0.0, 15.0);

    // 1. Order on AVAX for 10.0 units @ $25 = $250 notional
    // Proposed L1 notional = 825 + 250 = $1,075.00 > $1,000.00 max L1 cap!
    auto res1 = gate.evaluate_order("AVAXUSDT", 1, 10.0, 25.0);
    assert(!res1.is_approved);
    assert(res1.code == PortfolioRiskRejectCode::REJECT_CORRELATION_BUCKET_CAP_EXCEEDED);
    assert(std::abs(res1.proposed_bucket_gross_notional - 1075.0) < 1e-4);
    // Remaining bucket capacity: 1000 - 825 = 175, so allowed qty = 175 / 25 = 7.0
    assert(std::abs(res1.max_allowed_order_qty - 7.0) < 1e-4);
    std::cout << "  -> Rejected excess L1 correlation order as expected (allowed_qty="
              << res1.max_allowed_order_qty << ").\n";

    // 2. Order on AVAX for 6.0 units @ $25 = $150 notional
    // Proposed L1 notional = 825 + 150 = $975.00 <= $1,000.00 max L1 cap.
    auto res2 = gate.evaluate_order("AVAXUSDT", 1, 6.0, 25.0);
    assert(res2.is_approved);
    assert(res2.code == PortfolioRiskRejectCode::APPROVED);
    assert(std::abs(res2.proposed_bucket_gross_notional - 975.0) < 1e-4);
    assert(std::abs(res2.proposed_total_gross_notional - 975.0) < 1e-4);
    std::cout << "  -> Approved conforming L1 order (proposed_bucket="
              << res2.proposed_bucket_gross_notional << ").\n";

    // Update AVAX position to 6.0 units
    gate.register_or_update_symbol("AVAXUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_L1_BETA), 6.0, 25.0);
    // Now add DOGE (2,000 @ 0.15 = $300), PEPE (10,000 @ 0.010 = $100), UNI (40 @ 10 = $400)
    gate.register_or_update_symbol("DOGEUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_MEME_BETA), 2000.0, 0.15);
    gate.register_or_update_symbol("1000PEPEUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_MEME_BETA), 10000.0, 0.010);
    gate.register_or_update_symbol("UNIUSDT", static_cast<uint32_t>(CorrelationBucket::CRYPTO_DEFI), 40.0, 10.0);
    // Current total notional = 975 (L1) + 400 (Meme) + 400 (DeFi) = $1,775.00

    // 3. Order on LINK for 20.0 units @ $15 = $300 notional (DeFi bucket has 500 cap, current is 400, so bucket alone allows 100)
    // But total portfolio cap is $2,000.00!
    // Proposed total = 1775 + 300 = $2,075.00 > $2,000.00 portfolio ceiling!
    auto res3 = gate.evaluate_order("LINKUSDT", 1, 20.0, 15.0);
    assert(!res3.is_approved);
    assert(res3.code == PortfolioRiskRejectCode::REJECT_CORRELATION_BUCKET_CAP_EXCEEDED ||
           res3.code == PortfolioRiskRejectCode::REJECT_PORTFOLIO_GROSS_NOTIONAL_EXCEEDED);
    std::cout << "  -> Rejected order breaching total portfolio cap (proposed_total="
              << res3.proposed_total_gross_notional << ").\n";
}

static void test_mark_price_vs_last_price_divergence() {
    std::cout << "[TEST 2] Unrealized PnL Mark-Price vs Last-Price Divergence...\n";

    // Long BTC position
    int32_t side = 1;
    double entry_price = 60000.0;
    double qty = 1.0;
    double wallet_balance = 10000.0;
    double mmr = 0.005; // 0.5%
    double max_divergence_threshold_bps = 300.0; // 3.0%

    // Expected P_liq = (60000 * 1.0 - 10000) / (1.0 * (1.0 - 0.005)) = 50000 / 0.995 = 50251.25628
    double expected_p_liq = PerpetualMarkPriceRiskEngine::compute_liquidation_price(
        side, entry_price, qty, wallet_balance, mmr
    );
    assert(std::abs(expected_p_liq - (50000.0 / 0.995)) < 1e-4);

    // Scenario A: Normal market (Mark=62,000, LTP=61,990)
    auto m_normal = PerpetualMarkPriceRiskEngine::evaluate_perpetual_risk(
        side, entry_price, qty, 62000.0, 61990.0, wallet_balance, mmr, max_divergence_threshold_bps
    );
    assert(m_normal.action == MarkRiskAction::ACTION_SAFE);
    assert(!m_normal.is_outlier_wick_detected);
    assert(!m_normal.panic_liquidation_suppressed);
    assert(m_normal.unrealized_pnl_mark > 0.0);
    std::cout << "  -> Normal market: Action SAFE, uPnL_mark=" << m_normal.unrealized_pnl_mark << '\n';

    // Scenario B: Flash-Crash Outlier Wick on LTP (LTP drops to $48,000, while Mark is $61,500)
    // LTP is below P_liq ($50,251), but Mark price is completely safe!
    auto m_wick = PerpetualMarkPriceRiskEngine::evaluate_perpetual_risk(
        side, entry_price, qty, 61500.0, 48000.0, wallet_balance, mmr, max_divergence_threshold_bps
    );
    assert(m_wick.is_outlier_wick_detected);
    assert(m_wick.panic_liquidation_suppressed); // CRITICAL: Panic liquidation SUPPRESSED
    assert(m_wick.action == MarkRiskAction::ACTION_WARNING_DIVERGENCE);
    assert(m_wick.basis_divergence_bps > 2000.0); // > 2,000 bps divergence
    std::cout << "  -> Outlier wick detected (div=" << m_wick.basis_divergence_bps
              << " bps). Panic liquidation SUPPRESSED successfully.\n";

    // Scenario C: True Systemic Liquidation (Mark Price plunges to $50,000 <= P_liq)
    auto m_crash = PerpetualMarkPriceRiskEngine::evaluate_perpetual_risk(
        side, entry_price, qty, 50000.0, 50000.0, wallet_balance, mmr, max_divergence_threshold_bps
    );
    assert(m_crash.action == MarkRiskAction::ACTION_PANIC_LIQUIDATION_BREACH);
    std::cout << "  -> True Mark breach correctly classified as PANIC_LIQUIDATION_BREACH.\n";
}

static void test_partial_fill_vwap_and_fee_calculus() {
    std::cout << "[TEST 3] Partial-Fill Fee & Average Entry Price (VWAP) Calculus...\n";

    PositionVwapLedger ledger(1e-8);
    assert(ledger.state().is_flat);

    uint64_t t0 = 1700000000000000000ULL;

    // Fill 1: Buy 0.20 BTC @ $60,000.0, Maker (fee -0.0001)
    bool ok1 = ledger.record_fill(1, 0.20, 60000.0, -0.0001, true, t0);
    assert(ok1);
    assert(!ledger.state().is_flat);
    assert(std::abs(ledger.state().net_qty - 0.20) < 1e-12);
    assert(std::abs(ledger.state().avg_entry_price - 60000.0) < 1e-12);

    // Fill 2: Buy 0.30 BTC @ $60,200.0, Taker (fee +0.0004)
    bool ok2 = ledger.record_fill(1, 0.30, 60200.0, 0.0004, false, t0 + 1000);
    assert(ok2);
    // Expected avg entry: (0.20*60000 + 0.30*60200) / 0.50 = (12000 + 18060)/0.50 = 30060/0.50 = 60120.0
    assert(std::abs(ledger.state().net_qty - 0.50) < 1e-12);
    assert(std::abs(ledger.state().avg_entry_price - 60120.0) < 1e-12);

    // Fill 3: Buy 0.50 BTC @ $60,500.0, Maker (fee -0.0001)
    bool ok3 = ledger.record_fill(1, 0.50, 60500.0, -0.0001, true, t0 + 2000);
    assert(ok3);
    // Expected avg entry: (0.50*60120 + 0.50*60500) / 1.00 = 60310.0
    assert(std::abs(ledger.state().net_qty - 1.00) < 1e-12);
    assert(std::abs(ledger.state().avg_entry_price - 60310.0) < 1e-12);
    assert(std::abs(ledger.state().cumulative_realized_pnl - 0.0) < 1e-12); // No rPnL yet

    // Fill 4: Sell 0.40 BTC @ $61,000.0, Taker (fee +0.0004) -> PARTIAL CLOSE
    bool ok4 = ledger.record_fill(-1, 0.40, 61000.0, 0.0004, false, t0 + 3000);
    assert(ok4);
    // Key Invariant: avg_entry_price MUST REMAIN 60310.0!
    assert(std::abs(ledger.state().net_qty - 0.60) < 1e-12);
    assert(std::abs(ledger.state().avg_entry_price - 60310.0) < 1e-12);
    // Realized PnL: 0.40 * (61000 - 60310) = 0.40 * 690 = +276.0
    assert(std::abs(ledger.state().cumulative_realized_pnl - 276.0) < 1e-12);

    // Fill 5: Sell 0.60 BTC @ $61,500.0, Maker (fee -0.0001) -> FINAL CLOSE TO FLAT
    bool ok5 = ledger.record_fill(-1, 0.60, 61500.0, -0.0001, true, t0 + 4000);
    assert(ok5);
    // Additional Realized PnL: 0.60 * (61500 - 60310) = 0.60 * 1190 = +714.0
    // Total Realized PnL: 276.0 + 714.0 = +990.0
    assert(std::abs(ledger.state().cumulative_realized_pnl - 990.0) < 1e-12);

    // Fees:
    // Fill 1: 0.2 * 60000 * (-0.0001) = -1.20
    // Fill 2: 0.3 * 60200 * (+0.0004) = +7.224
    // Fill 3: 0.5 * 60500 * (-0.0001) = -3.025
    // Fill 4: 0.4 * 61000 * (+0.0004) = +9.760
    // Fill 5: 0.6 * 61500 * (-0.0001) = -3.690
    // Net fees = -1.20 + 7.224 - 3.025 + 9.760 - 3.690 = 9.069
    assert(std::abs(ledger.state().cumulative_fees - 9.069) < 1e-12);
    // Net Realized PnL = 990.0 - 9.069 = 980.931
    assert(std::abs(ledger.state().net_realized_pnl - 980.931) < 1e-12);

    std::cout << "  -> 5 partial fills verified: avg_entry matches to 1e-12, net_rPnL="
              << ledger.state().net_realized_pnl << '\n';
}

static void test_zero_position_state_reset_and_dust_cleanliness() {
    std::cout << "[TEST 4] Zero-Position State Reset (Flat Cleanliness & 1e-16 Dust)...\n";

    PositionVwapLedger ledger(1e-8);
    uint64_t t0 = 1700000000000000000ULL;

    // Simulate IEEE-754 subtraction dust: 0.1 + 0.2 - 0.3
    // In raw doubles: 0.1 + 0.2 - 0.3 = 5.551115123125783e-17
    ledger.record_fill(1, 0.1, 50000.0, 0.0, false, t0);
    ledger.record_fill(1, 0.2, 50000.0, 0.0, false, t0 + 100);
    ledger.record_fill(-1, 0.3, 50000.0, 0.0, false, t0 + 200);

    // State MUST be completely flat with exact zeros
    const auto& st = ledger.state();
    assert(st.is_flat);
    assert(st.net_qty == 0.0);
    assert(st.net_lots == 0);
    assert(st.avg_entry_price == 0.0);
    assert(st.gross_notional == 0.0);
    assert(st.open_timestamp_ns == 0);

    // Open a new trade on a completely different asset (e.g. SOL @ 150.0)
    ledger.record_fill(1, 2.0, 150.0, 0.0004, false, t0 + 1000);
    const auto& st_new = ledger.state();
    assert(!st_new.is_flat);
    assert(std::abs(st_new.net_qty - 2.0) < 1e-12);
    // Entry price MUST be exactly 150.0, unaffected by previous trade or dust!
    assert(std::abs(st_new.avg_entry_price - 150.0) < 1e-12);
    assert(st_new.open_timestamp_ns == t0 + 1000);

    std::cout << "  -> Zero-state reset verified: residual 1e-16 dust eliminated, new entry price pristine.\n";
}

int main() {
    std::cout << "========================================================================\n";
    std::cout << "  TANGO MULTI-SYMBOL PORTFOLIO, MARGIN & PNL ACCOUNTING NATIVE AUDIT   \n";
    std::cout << "========================================================================\n";

    test_multi_symbol_exposure_and_correlation_cap();
    test_mark_price_vs_last_price_divergence();
    test_partial_fill_vwap_and_fee_calculus();
    test_zero_position_state_reset_and_dust_cleanliness();

    std::cout << "========================================================================\n";
    std::cout << "  ALL MULTI-SYMBOL PORTFOLIO, MARGIN & PNL AUDIT GATES PASSED!         \n";
    std::cout << "========================================================================\n";
    return 0;
}
