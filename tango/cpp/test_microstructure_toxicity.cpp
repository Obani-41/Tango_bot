#include <iostream>
#include <cassert>
#include <cmath>
#include "fast_microstructure_toxicity.hpp"

using namespace tango::microstructure;

void test_vpin_and_toxicity() {
    std::cout << "[CHECK] Running VPIN & Order Flow Toxicity Engine Harness...\n";
    VpinToxicityEngine engine(10.0, 0.65);

    // Ingest 25 buyer-initiated trades of 10.0 qty each (pure one-sided flow)
    for (int i = 0; i < 25; ++i) {
        engine.on_trade(65000.0 + i, 10.0, +1, 1000000000ULL + i * 1000000ULL);
    }

    std::cout << "  -> VPIN: " << engine.vpin() << "\n";
    std::cout << "  -> Trade Sign Autocorrelation (rho_1): " << engine.trade_autocorrelation() << "\n";
    std::cout << "  -> Quote Widening Factor: " << engine.quote_widening_factor() << "x\n";
    std::cout << "  -> Is Toxic Flow Detected: " << (engine.is_toxic_flow() ? "YES" : "NO") << "\n";

    assert(engine.vpin() >= 0.65);
    assert(engine.is_toxic_flow());
    assert(engine.quote_widening_factor() >= 1.75);
}

void test_pennying_and_queue_jump() {
    std::cout << "[CHECK] Running Queue-Jump & Pennying Detection Harness...\n";
    PennyingAndQueueJumpDetector detector(0.10, 0.005);

    // Our passive BUY quote is active at 65000.00
    detector.set_active_quote(65000.00, +1);

    const uint64_t t0 = 1000000000ULL;
    // Competing bot pennies with micro size (0.001) at 65000.10 (active + 0.10)
    for (int i = 0; i < 4; ++i) {
        detector.on_depth_update(65000.10, 0.001, +1, t0 + i * 20000000ULL);
    }

    std::cout << "  -> Recent Pennying Events: " << detector.pennying_count() << "\n";
    auto action = detector.evaluate_action();
    std::cout << "  -> Recommended Action: " << (action == PennyingResponseAction::SWITCH_TO_DYNAMIC_PEG ? "SWITCH_TO_DYNAMIC_PEG" : "NONE") << "\n";

    assert(detector.pennying_count() == 4);
    assert(action == PennyingResponseAction::SWITCH_TO_DYNAMIC_PEG);
}

void test_cross_asset_contagion() {
    std::cout << "[CHECK] Running Cross-Asset Lead-Lag Contagion Filter Harness...\n";
    CrossAssetContagionFilter filter(0.40); // 0.40% threshold

    const uint64_t t0 = 1000000000000ULL;
    filter.on_lead_asset_tick(65000.0, t0);

    // Sudden 0.5% move in 600 ms (65000 -> 64675)
    filter.on_lead_asset_tick(64675.0, t0 + 600000000ULL);

    std::cout << "  -> Lead Asset Momentum: " << filter.lead_momentum_pct() << "%\n";
    std::cout << "  -> Should Pause Altcoins: " << (filter.should_pause_altcoin() ? "YES" : "NO") << "\n";

    assert(filter.should_pause_altcoin());
    assert(filter.lead_momentum_pct() >= 0.40);
}

void test_spread_realization_tca() {
    std::cout << "[CHECK] Running Effective Spread vs Quoted Spread Realization TCA Harness...\n";
    SpreadRealizationTcaEngine engine(1.25);

    // Quoted Bid: 65000.0, Ask: 65001.0, Mid: 65000.5 -> Quoted Spread = 1.00
    // Fill Price: 65001.50 -> Effective Spread = 2 * (65001.50 - 65000.50) = 2.00
    // Ratio = 2.00 / 1.00 = 2.00 > 1.25
    for (int i = 0; i < 5; ++i) {
        auto rec = engine.record_taker_fill(65001.50, 65000.50, 65000.00, 65001.00, +1);
        assert(rec.is_excessive_slippage);
        assert(std::abs(rec.realization_ratio - 2.0) < 1e-4);
    }

    std::cout << "  -> Rolling Realization Ratio: " << engine.rolling_ratio() << "\n";
    std::cout << "  -> Excessive Slippage Fills: " << engine.excessive_count() << "\n";
    std::cout << "  -> Has Structural Slippage: " << (engine.has_structural_slippage() ? "YES" : "NO") << "\n";

    assert(engine.has_structural_slippage());
    assert(engine.excessive_count() == 5);
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO QUANTITATIVE MICROSTRUCTURE & TOXICITY PHYSICS HARNESS\n";
    std::cout << "============================================================\n";

    test_vpin_and_toxicity();
    test_pennying_and_queue_jump();
    test_cross_asset_contagion();
    test_spread_realization_tca();

    std::cout << "============================================================\n";
    std::cout << "ALL MICROSTRUCTURE & TOXICITY PHYSICS TESTS PASSED\n";
    std::cout << "============================================================\n";
    return 0;
}
