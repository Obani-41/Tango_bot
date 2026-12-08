#include "fast_quant_attribution_stress.hpp"
#include <iostream>
#include <cassert>
#include <cmath>
#include <vector>
#include <random>

using namespace tango::attribution;

void test_pnl_waterfall_decomposition() {
    std::cout << "[TEST 1] PnL Waterfall Decomposition Engine...\n";

    std::vector<TradeAttributionRecord> trades;

    // Trade 1: Passive Maker BUY 1.0 BTC @ 59,990 (arrival mid 60,000, exit mid 60,500, fee -1.5 rebate)
    // Gross alpha: +1.0 * (60,500 - 60,000) = +500.0
    // Spread capture: +1.0 * (60,000 - 59,990) = +10.0
    // Slippage: 0.0
    // Net fee: -1.5
    trades.push_back({
        .trade_id = 101,
        .side = 1,
        .is_maker = 1,
        .price = 59990.0,
        .quantity = 1.0,
        .arrival_mid = 60000.0,
        .exit_mid = 60500.0,
        .fee_usd = -1.5
    });

    // Trade 2: Aggressive Taker SELL 1.0 BTC @ 60,490 (arrival mid 60,500, exit mid 60,100, fee 12.0)
    // Gross alpha: -1.0 * (60,100 - 60,500) = +400.0
    // Spread capture: 0.0
    // Slippage: 1.0 * (60,500 - 60,490) = 10.0
    // Net fee: +12.0
    trades.push_back({
        .trade_id = 102,
        .side = -1,
        .is_maker = 0,
        .price = 60490.0,
        .quantity = 1.0,
        .arrival_mid = 60500.0,
        .exit_mid = 60100.0,
        .fee_usd = 12.0
    });

    // Funding carry: +25.0 USD
    double total_funding = 25.0;

    auto res = PnlWaterfallAttributionEngine::decompose(trades, total_funding);

    std::cout << "  Alpha: $" << res.gross_signal_alpha_usd << "\n"
              << "  Spread Capture: $" << res.bid_ask_spread_capture_usd << "\n"
              << "  Slippage: $" << res.market_impact_slippage_usd << "\n"
              << "  Fees: $" << res.net_exchange_fees_usd << "\n"
              << "  Funding: $" << res.funding_carry_usd << "\n"
              << "  Net PnL: $" << res.net_realized_pnl_usd << "\n"
              << "  Discrepancy: $" << res.reconciliation_discrepancy_usd << "\n"
              << "  Diag: " << res.diagnostic_summary << "\n";

    assert(std::fabs(res.gross_signal_alpha_usd - 900.0) < 1e-4);
    assert(std::fabs(res.bid_ask_spread_capture_usd - 10.0) < 1e-4);
    assert(std::fabs(res.market_impact_slippage_usd - 10.0) < 1e-4);
    assert(std::fabs(res.net_exchange_fees_usd - 10.5) < 1e-4);
    assert(std::fabs(res.funding_carry_usd - 25.0) < 1e-4);
    
    // Net PnL = 900 + 10 - 10 - 10.5 + 25 = 914.5 USD
    assert(std::fabs(res.net_realized_pnl_usd - 914.5) < 1e-4);
    assert(std::fabs(res.reconciliation_discrepancy_usd) < 1e-6);

    std::cout << "[PASS] PnL Waterfall Decomposition Engine verified with zero discrepancy.\n";
}

void test_counterfactual_opportunity_logger() {
    std::cout << "[TEST 2] Counterfactual Shadow Opportunity Cost Logger...\n";

    CounterfactualOpportunityLogger logger;

    // Case A: Buy order rejected at 60,000, 5 seconds later mid fell to 59,700 (-$300/BTC)
    // Toxic flow avoided! Saved 2.0 BTC * 300 = $600.0
    logger.record_missed_event(1, 10, 1, 60000.0, 2.0, 1000000000ULL, 59700.0, "SPREAD_GATE_WIDENED");

    // Case B: Sell order rejected at 60,000, 5 seconds later mid rallied to 60,400 (adverse to short)
    // Toxic flow avoided! Saved 1.0 BTC * 400 = $400.0
    logger.record_missed_event(2, 10, -1, 60000.0, 1.0, 1005000000ULL, 60400.0, "VOLATILITY_BURST_CIRCUIT");

    // Case C: Buy order rejected at 60,000, 5 seconds later mid rose to 60,250 (favorable to long)
    // Profitable flow choked! Choked 1.0 BTC * 250 = $250.0
    logger.record_missed_event(3, 10, 1, 60000.0, 1.0, 1010000000ULL, 60250.0, "PASSIVE_LIMIT_MISS_1_TICK");

    auto summary = logger.get_summary();

    std::cout << "  Total Rejections: " << summary.total_missed_events << "\n"
              << "  Toxic Avoided: " << summary.toxic_flow_avoided_count << "\n"
              << "  Profitable Choked: " << summary.profitable_flow_choked_count << "\n"
              << "  Losses Avoided: $" << summary.total_losses_avoided_usd << "\n"
              << "  Profits Choked: $" << summary.total_profits_choked_usd << "\n"
              << "  Net Filter Benefit: $" << summary.net_filter_benefit_usd << "\n"
              << "  Diag: " << summary.diagnostic_summary << "\n";

    assert(summary.total_missed_events == 3);
    assert(summary.toxic_flow_avoided_count == 2);
    assert(summary.profitable_flow_choked_count == 1);
    assert(std::fabs(summary.total_losses_avoided_usd - 1000.0) < 1e-4);
    assert(std::fabs(summary.total_profits_choked_usd - 250.0) < 1e-4);
    assert(std::fabs(summary.net_filter_benefit_usd - 750.0) < 1e-4);

    std::cout << "[PASS] Counterfactual Opportunity Logger verified.\n";
}

void test_copula_tail_stress_simulation() {
    std::cout << "[TEST 3] Copula / Tail-Dependence Stress Simulator...\n";

    // Simulate 5 assets over 200 periods: normal mild correlation (0.4-0.5),
    // but extreme joint left-tail events (market crash)
    const size_t num_assets = 5;
    const size_t num_obs = 200;
    std::vector<double> returns(num_assets * num_obs, 0.0);

    std::mt19937 rng(42); // NOLINT(cert-msc32-c,cert-msc51-cpp)
    std::normal_distribution<double> norm(0.0005, 0.015);
    std::uniform_real_distribution<double> unif(0.0, 1.0);

    for (size_t t = 0; t < num_obs; ++t) {
        bool crash_day = (unif(rng) < 0.08); // 8% tail crash probability
        double market_shock = crash_day ? -0.08 : norm(rng);

        for (size_t i = 0; i < num_assets; ++i) {
            double idiosyncratic = norm(rng) * 0.7;
            returns[i * num_obs + t] = market_shock + idiosyncratic;
        }
    }

    auto rep = CopulaTailStressEngine::simulate_tail_crash(
        returns.data(), num_assets, num_obs, 1000000.0, 0.05
    );

    std::cout << "  Pearson Avg: " << rep.pearson_correlation_avg << "\n"
              << "  Tail Lambda_L: " << rep.lower_tail_dependence_lambda << "\n"
              << "  Stressed Crash Rho: " << rep.crash_correlation_stressed << "\n"
              << "  Normal VaR (99%): $" << rep.normal_portfolio_var_usd << "\n"
              << "  Copula Tail CVaR: $" << rep.tail_stress_portfolio_cvar_usd << "\n"
              << "  Haircut Multiplier: " << rep.notional_haircut_multiplier << "\n"
              << "  Diag: " << rep.diagnostic_summary << "\n";

    assert(rep.pearson_correlation_avg > 0.20 && rep.pearson_correlation_avg < 0.90);
    assert(rep.lower_tail_dependence_lambda >= 0.0);
    assert(rep.crash_correlation_stressed >= 0.90);
    assert(rep.tail_stress_portfolio_cvar_usd > rep.normal_portfolio_var_usd);
    assert(rep.notional_haircut_multiplier > 0.0 && rep.notional_haircut_multiplier <= 1.0);

    std::cout << "[PASS] Copula / Tail-Dependence Stress Simulator verified.\n";
}

void test_deflated_sharpe_ratio() {
    std::cout << "[TEST 4] Deflated Sharpe Ratio (DSR) & Multiple Testing...\n";

    // Single trial (N=1), observed SR = 2.5: should pass with very high DSR (> 0.99)
    auto rep1 = DeflatedSharpeEngine::compute_dsr(2.5, 1, 252, -0.3, 3.5);
    std::cout << "  N=1: DSR=" << rep1.deflated_sharpe_ratio << ", Sig=" << rep1.is_statistically_significant
              << " [E[max]=" << rep1.expected_max_sharpe_null << "]\n";
    assert(rep1.is_statistically_significant == 1);
    assert(rep1.deflated_sharpe_ratio > 0.95);

    // Overfitting trial (N=5000 parameter combinations tested), observed SR = 1.4:
    // With 5000 trials, an SR of 1.4 is expected by sheer data mining / luck!
    auto rep2 = DeflatedSharpeEngine::compute_dsr(1.4, 5000, 252, -0.5, 5.0);
    std::cout << "  N=5000: DSR=" << rep2.deflated_sharpe_ratio << ", Sig=" << rep2.is_statistically_significant
              << " [E[max]=" << rep2.expected_max_sharpe_null << "]\n";
    assert(rep2.is_statistically_significant == 0);
    assert(rep2.deflated_sharpe_ratio < 0.95);

    // Robust high-alpha strategy (N=100 trials, observed SR = 3.5):
    // Even after testing 100 variations, SR = 3.5 easily clears the multiple-testing threshold
    auto rep3 = DeflatedSharpeEngine::compute_dsr(3.5, 100, 504, -0.2, 4.0);
    std::cout << "  N=100: DSR=" << rep3.deflated_sharpe_ratio << ", Sig=" << rep3.is_statistically_significant
              << " [E[max]=" << rep3.expected_max_sharpe_null << "]\n";
    assert(rep3.is_statistically_significant == 1);
    assert(rep3.deflated_sharpe_ratio >= 0.95);

    std::cout << "[PASS] Deflated Sharpe Ratio (DSR) verified.\n";
}

int main() {
    std::cout << "==========================================================\n";
    std::cout << "RUNNING TANGO PACKAGE 37 NATIVE QUANT ATTRIBUTION SUITE\n";
    std::cout << "==========================================================\n";

    test_pnl_waterfall_decomposition();
    test_counterfactual_opportunity_logger();
    test_copula_tail_stress_simulation();
    test_deflated_sharpe_ratio();

    std::cout << "==========================================================\n";
    std::cout << "ALL PACKAGE 37 NATIVE TESTS PASSED WITH 100% INTEGRITY!\n";
    std::cout << "==========================================================\n";

    return 0;
}
