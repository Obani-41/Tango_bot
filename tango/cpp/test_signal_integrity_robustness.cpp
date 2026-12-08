#include "fast_signal_integrity_robustness.hpp"
#include <iostream>
#include <cassert>
#include <cmath>

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO SIGNAL INTEGRITY & ADVERSARIAL ROBUSTNESS TEST SUITE  \n";
    std::cout << "============================================================\n";

    // CHECK 1: Lookahead Bias & Local Receipt Timestamping Audit
    std::cout << "[CHECK 1] Auditing Lookahead Bias & Wire Latency Invariants...\n";
    {
        tango::signals::SignalTimestampPipeline pipeline(1'000'000'000ULL); // 1.0 second rolling window

        // Event 1: Sent at E=100ms, Received at recv=105ms (5ms wire latency)
        uint64_t e1 = 100'000'000ULL;
        uint64_t r1 = 105'000'000ULL;
        pipeline.ingest_event(e1, r1, 95000.0, 1.0, 1);

        // Event 2: Sent at E=145ms, Received at recv=155ms (10ms wire latency)
        uint64_t e2 = 145'000'000ULL;
        uint64_t r2 = 155'000'000ULL;
        pipeline.ingest_event(e2, r2, 95010.0, 2.0, 1);

        // Event 3: Sent at E=195ms, Received at recv=210ms (15ms wire latency)
        uint64_t e3 = 195'000'000ULL;
        uint64_t r3 = 210'000'000ULL;
        pipeline.ingest_event(e3, r3, 95050.0, 5.0, 1);

        // Point-in-time query at local receipt time T_q = 200ms
        uint64_t query_t = 200'000'000ULL;

        // Verify audit event visibility for Event 3
        auto st3 = pipeline.audit_event_visibility(e3, r3, query_t);
        assert(st3 == tango::signals::EventFilterStatus::REJECTED_LOOKAHEAD_WIRE_DELAY);
        std::cout << "  -> Event 3 (E=195ms, recv=210ms) correctly rejected at T_q=200ms (Lookahead Wire Delay prevented).\n";

        // Compute rolling indicators strictly at T_q=200ms
        double vwap = 0.0;
        double cvd = 0.0;
        double vol = 0.0;
        size_t samples = 0;
        pipeline.compute_rolling_indicators(query_t, &vwap, &cvd, &vol, &samples);

        // Only Event 1 (1.0 @ 95000) and Event 2 (2.0 @ 95010) should be included!
        assert(samples == 2);
        assert(std::abs(vol - 3.0) < 1e-6);
        double expected_vwap = (1.0 * 95000.0 + 2.0 * 95010.0) / 3.0;
        assert(std::abs(vwap - expected_vwap) < 1e-4);
        assert(std::abs(cvd - 3.0) < 1e-6);
        std::cout << "  -> Verified Rolling VWAP: $" << vwap << " with exactly " << samples << " samples (Zero lookahead leakage).\n";
    }

    // CHECK 2: Non-Stationarity & Tick-Size Regime Adaptation
    std::cout << "[CHECK 2] Auditing Microstructure Tick-Size Regime Adaptation...\n";
    {
        tango::signals::RegimeAdaptiveMicrostructureEngine engine(0.10, 0.001, 0.10);
        engine.record_trade_fill(0.5);
        engine.record_trade_fill(1.5); // Average trade size ~ 1.0

        double best_bid = 94999.0;
        double best_ask = 95001.0; // Spread = $2.00, Mid = $95000.0
        double bid_qty = 5.0;
        double ask_qty = 5.0;

        auto m1 = engine.evaluate(best_bid, best_ask, bid_qty, ask_qty);
        double raw_ticks_1 = (best_ask - best_bid) / engine.get_tick_size(); // 2.0 / 0.10 = 20 ticks
        std::cout << "  -> Regime 1 (tickSize=$0.10): Spread = " << m1.spread_bps << " bps | Raw Ticks = " << raw_ticks_1 << "\n";

        // Dynamic regime shift: Exchange updates tickSize from $0.10 to $0.01 (10x split)
        engine.on_tick_size_regime_change(0.01, 0.0001);
        auto m2 = engine.evaluate(best_bid, best_ask, bid_qty, ask_qty);
        double raw_ticks_2 = (best_ask - best_bid) / engine.get_tick_size(); // 2.0 / 0.01 = 200 ticks

        // The raw ticks jumped 10x (20 -> 200), but spread_bps MUST remain invariant!
        assert(std::abs(m1.spread_bps - m2.spread_bps) < 1e-6);
        assert(std::abs(raw_ticks_2 - 10.0 * raw_ticks_1) < 1e-6);
        assert(m2.regime_version == 2);
        std::cout << "  -> Regime 2 (tickSize=$0.01): Spread = " << m2.spread_bps << " bps | Raw Ticks = " << raw_ticks_2 << "\n";
        std::cout << "  -> Scale-Invariance Proven: Normalized Spread Invariant (" << m2.spread_bps << " bps), Queue Depth Multiple: " << m2.normalized_depth_ratio << "x\n";
    }

    // CHECK 3: Adversarial Order-Book Spoof & Wash-Print Filtering
    std::cout << "[CHECK 3] Auditing Adversarial Trade-Tape Wash & Outlier Filtering...\n";
    {
        tango::signals::AdversarialTradeTapeFilter tape_filter(50.0, 50'000ULL); // 50 bps tolerance, 50us wash window
        tape_filter.update_bbo(95000.0, 95002.0); // BBO $95,000 / $95,002

        // 1. Valid print inside BBO
        auto r1 = tape_filter.filter_and_ingest_trade(101, 95001.0, 0.5, 1, 1'000'000ULL);
        assert(r1 == tango::signals::TapeFilterResult::VALID_PRINT);

        // 2. Anomalous outlier print (e.g. liquidation or out-of-band print at $89,000)
        auto r2 = tape_filter.filter_and_ingest_trade(102, 89000.0, 2.0, -1, 1'001'000ULL);
        assert(r2 == tango::signals::TapeFilterResult::REJECT_ANOMALOUS_OUTLIER);
        std::cout << "  -> Anomalous outlier print ($89,000 vs BBO $95,000) intercepted and isolated.\n";

        // 3. Wash trade / Self trade: Buy 1.0 @ $95,001 followed 10us later by Sell 1.0 @ $95,001
        auto r3 = tape_filter.filter_and_ingest_trade(103, 95001.0, 1.0, 1, 2'000'000ULL);
        assert(r3 == tango::signals::TapeFilterResult::VALID_PRINT);
        auto r4 = tape_filter.filter_and_ingest_trade(104, 95001.0, 1.0, -1, 2'000'010ULL);
        assert(r4 == tango::signals::TapeFilterResult::REJECT_WASH_SELF_TRADE);
        std::cout << "  -> Zero-net-impact wash print intercepted (Matching opposite side within 10us).\n";

        // 4. Flash spoof cancel: Insertion canceled in 500us with zero fill
        auto r5 = tape_filter.evaluate_cancel_intent(3'000'000ULL, 3'000'500ULL, 0.0);
        assert(r5 == tango::signals::TapeFilterResult::REJECT_FLASH_SPOOF_FLICKER);
        std::cout << "  -> Flash spoof cancel intercepted (500us lifetime, zero fill).\n";

        assert(tape_filter.get_clean_trades() == 2);
        assert(tape_filter.get_filtered_outliers() == 1);
        assert(tape_filter.get_filtered_washes() == 1);
        assert(tape_filter.get_filtered_spoofs() == 1);
        std::cout << "  -> Clean realized volatility: " << tape_filter.get_clean_volatility_bps() << " bps (Uncorrupted by outliers).\n";
    }

    // CHECK 4: Parameter Sensitivity & Monte Carlo Perturbation
    std::cout << "[CHECK 4] Auditing Parameter Sensitivity & Plateau Robustness (+/-15%)...\n";
    {
        tango::signals::StrategyParams baseline{2.0, 3.0, 0.60}; // z=2.0, tau=3.0s, obi=0.60
        double baseline_sharpe = 3.25;

        auto res = tango::signals::ParameterPerturbationAuditor::audit_plateau_robustness(baseline, 0.15, baseline_sharpe);

        std::cout << "  -> Tested " << res.total_scenarios_tested << " perturbed parameter scenarios across +/-15% hypercube.\n";
        std::cout << "  -> Baseline Sharpe: " << res.baseline_sharpe << " | Min Perturbed Sharpe: " << res.min_perturbed_sharpe << "\n";
        std::cout << "  -> Mean Perturbed Sharpe: " << res.mean_perturbed_sharpe << " | Max Degradation: " << res.max_degradation_pct << "%\n";

        assert(res.is_robust_plateau == 1);
        assert(res.max_degradation_pct < 20.0);
        std::cout << "  -> [PASS] Degradation < 20.0%: Proven wide convex performance plateau (No overfitted knife-edge).\n";
    }

    std::cout << "============================================================\n";
    std::cout << "ALL SIGNAL INTEGRITY & ADVERSARIAL ROBUSTNESS CHECKS PASSED \n";
    std::cout << "============================================================\n";
    return 0;
}
