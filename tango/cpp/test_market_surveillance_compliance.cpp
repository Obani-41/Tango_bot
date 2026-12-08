#include "fast_market_surveillance_compliance.hpp"
#include <iostream>
#include <cassert>
#include <vector>

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO MARKET ABUSE SURVEILLANCE & COMPLIANCE TEST SUITE     \n";
    std::cout << "============================================================\n";

    // CHECK 1: Anti-Spoofing & Non-BBO Layering Self-Surveillance
    std::cout << "[CHECK 1] Auditing Anti-Spoofing & Non-BBO Layering Guards...\n";
    {
        tango::surveillance::AntiSpoofingSurveillance surveillance;

        // 1a: Place passive buy order 3.0 ticks away from best bid
        // Best Bid = 65000, Best Ask = 65001, Tick size = 1.0 -> Buy at 64997 is 3.0 ticks away
        uint64_t spoof_order_id = 9001;
        surveillance.record_order_placement(
            spoof_order_id, 1, 1, 64997.0, 5.0, 65000.0, 65001.0, 1.0, 1000000000ULL
        );

        // 1b: Execute aggressive fill on OPPOSITE side (SELL side fill)
        uint64_t opp_order_id = 9002;
        surveillance.record_fill(opp_order_id, -1, 1050000000ULL); // 50 ms later

        // 1c: Immediately cancel passive non-BBO buy order 40 ms after opposite fill
        tango::surveillance::SpoofingAlert alert{};
        bool ok = surveillance.evaluate_cancel(spoof_order_id, 1090000000ULL, &alert);
        assert(!ok); // Spoofing violation!
        assert(alert.order_id == spoof_order_id);
        assert(alert.cancel_latency_after_fill_ms == 40.0);
        assert(alert.ticks_from_bbo == 3.0);
        std::cout << "  -> Spoofing pattern detected: Non-BBO order (3.0 ticks) canceled 40.0 ms after opposite fill.\n";

        auto rep = surveillance.get_report();
        assert(rep.spoofing_patterns_detected == 1);
        assert(rep.is_compliant == 0);
        std::cout << "  -> Surveillance Engine: Correctly tripped compliance alarm on post-fill cancel.\n";
    }

    // CHECK 2: Momentum Ignition & Quote-Stuffing Breaker (min_quote_lifetime_ms)
    std::cout << "[CHECK 2] Auditing Quote-Stuffing Breaker & Minimum Resting Lifetime...\n";
    {
        tango::surveillance::QuoteStuffingBreaker breaker(30.0); // 30 ms min lifetime

        uint64_t q1 = 1001;
        uint64_t insert_time = 1000000000ULL;
        breaker.register_quote(q1, 1, 1, 65000.0, insert_time);

        char reason[128];

        // 2a: Rapid cancel after 2 ms (no adverse move, no kill-switch) -> BLOCKED
        int res1 = breaker.evaluate_cancel(q1, insert_time + 2000000ULL, 65001.0, 0, reason, sizeof(reason));
        assert(res1 == 0);
        std::cout << "  -> Sub-millisecond cancel attempt blocked: " << reason << "\n";

        // 2b: Cancel after 2 ms with ADVERSE PRICE MOVE (mid dropped to 64999.0) -> PERMITTED
        uint64_t q2 = 1002;
        breaker.register_quote(q2, 1, 1, 65000.0, insert_time);
        int res2 = breaker.evaluate_cancel(q2, insert_time + 2000000ULL, 64999.0, 0, reason, sizeof(reason));
        assert(res2 == 1);
        std::cout << "  -> Adverse price move exemption verified: " << reason << "\n";

        // 2c: Cancel with EMERGENCY KILL-SWITCH -> PERMITTED
        uint64_t q3 = 1003;
        breaker.register_quote(q3, 1, 1, 65000.0, insert_time);
        int res3 = breaker.evaluate_cancel(q3, insert_time + 2000000ULL, 65002.0, 1, reason, sizeof(reason));
        assert(res3 == 1);
        std::cout << "  -> Emergency kill-switch exemption verified: " << reason << "\n";

        // 2d: Compliant cancel after 35 ms (> 30 ms min lifetime) -> PERMITTED
        uint64_t q4 = 1004;
        breaker.register_quote(q4, 1, 1, 65000.0, insert_time);
        int res4 = breaker.evaluate_cancel(q4, insert_time + 35000000ULL, 65001.0, 0, reason, sizeof(reason));
        assert(res4 == 1);
        std::cout << "  -> Compliant resting lifetime verified: " << reason << "\n";
    }

    // CHECK 3: Cross-Account / Multi-Instance Self-Trade Prevention (STP)
    std::cout << "[CHECK 3] Auditing Cross-Account / Multi-Instance Self-Trade Prevention (STP)...\n";
    {
        // Default mode: EXPIRE_MAKER
        tango::surveillance::SelfTradePreventionGuard stp(1001, tango::surveillance::StpMode::EXPIRE_MAKER);

        // Bot A on sub-account "sub_fast_scalper" places resting SELL limit order at 65000
        stp.register_resting_order(5001, "sub_fast_scalper", 1001, -1, 65000.0, 1.0);

        // Bot B on sub-account "sub_mean_reversion" submits crossing BUY limit order at 65005
        uint64_t conflict_id = 0;
        char action[128];
        int safe = stp.screen_incoming_order(5002, "sub_mean_reversion", 1001, 1, 65005.0, 1.0, &conflict_id, action, sizeof(action));

        // In EXPIRE_MAKER mode, resting maker order 5001 is canceled, so taker can route safely without crossing!
        assert(safe == 1);
        assert(conflict_id == 5001);
        std::cout << "  -> Cross-Account match intercepted: " << action << "\n";

        auto rep = stp.get_report();
        assert(rep.potential_crosses_intercepted == 1);
        assert(rep.public_wash_trades == 0);
        assert(rep.is_compliant == 1);
        std::cout << "  -> STP Guard Verified: Zero public wash trades, cross intercepted pre-trade.\n";
    }

    // CHECK 4: Wash-Trade & Circular Volume Compliance Audit
    std::cout << "[CHECK 4] Auditing Trade Log for Sub-10ms Circular Wash Volume...\n";
    {
        // 4a: Circular wash trade scenario (Buy 1.0 BTC at 65000, Sell 1.0 BTC at 65000 within 2 ms)
        std::vector<tango::surveillance::ExecutedFillRecord> wash_fills;
        tango::surveillance::ExecutedFillRecord f1{1, 1, 1, 65000.0, 1.0, 1000000000ULL, "BTC/USDT", "sub_1"};
        tango::surveillance::ExecutedFillRecord f2{2, 2, -1, 65000.0, 1.0, 1002000000ULL, "BTC/USDT", "sub_2"}; // 2ms later
        wash_fills.push_back(f1);
        wash_fills.push_back(f2);

        auto rep_wash = tango::surveillance::WashTradeCircularVolumeAuditor::audit_trade_log(wash_fills, 10000000ULL);
        assert(rep_wash.is_compliant == 0);
        assert(rep_wash.circular_roundtrips_detected == 1);
        assert(rep_wash.circular_volume_usd == 65000.0);
        std::cout << "  -> Circular wash trade detected: 1 round-trip within 2 ms ($65,000 USD) flagged!\n";

        // 4b: Legitimate independent trades (> 500 ms apart)
        std::vector<tango::surveillance::ExecutedFillRecord> legit_fills;
        tango::surveillance::ExecutedFillRecord l1{1, 1, 1, 65000.0, 1.0, 1000000000ULL, "BTC/USDT", "sub_1"};
        tango::surveillance::ExecutedFillRecord l2{2, 2, -1, 65200.0, 1.0, 1600000000ULL, "BTC/USDT", "sub_2"}; // 600ms later
        legit_fills.push_back(l1);
        legit_fills.push_back(l2);

        auto rep_legit = tango::surveillance::WashTradeCircularVolumeAuditor::audit_trade_log(legit_fills, 10000000ULL);
        assert(rep_legit.is_compliant == 1);
        assert(rep_legit.circular_roundtrips_detected == 0);
        std::cout << "  -> Compliant Trade Log: Zero circular round-trips detected.\n";
    }

    std::cout << "============================================================\n";
    std::cout << "ALL MARKET SURVEILLANCE & COMPLIANCE CHECKS PASSED          \n";
    std::cout << "============================================================\n";
    return 0;
}
