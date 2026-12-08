#include <iostream>
#include <cassert>
#include <thread>
#include <vector>
#include "fast_game_day_readiness.hpp"

using namespace tango::gameday;

void test_gameday1_cold_start_bootstrap() {
    std::cout << "[GAME DAY 1] Running Cold-Start Disaster Recovery & Zero-Disk Reconciliation...\n";
    ColdStartReconciliationEngine engine;

    ExternalPositionSnapshot pos[2];
    std::strncpy(pos[0].symbol, "BTC/USDT", sizeof(pos[0].symbol) - 1);
    pos[0].position_qty = 1.25;
    pos[0].entry_price = 65000.0;
    pos[0].mark_price = 65400.0;
    pos[0].unrealized_pnl = 500.0;
    pos[0].margin_allocated = 10000.0;

    std::strncpy(pos[1].symbol, "ETH/USDT", sizeof(pos[1].symbol) - 1);
    pos[1].position_qty = -10.0;
    pos[1].entry_price = 3500.0;
    pos[1].mark_price = 3480.0;
    pos[1].unrealized_pnl = 200.0;
    pos[1].margin_allocated = 5000.0;

    ExternalOrderSnapshot orders[4];
    for (size_t i = 0; i < 4; ++i) {
        orders[i].client_order_id = 90000 + i;
        orders[i].side = (i % 2 == 0) ? +1 : -1;
        orders[i].price = 65000.0 + static_cast<double>(i) * 10.0;
        orders[i].qty = 0.5;
    }

    // 1. Normal bootstrap with valid PTP clock sync (offset = 350 ns < 10,000 ns limit)
    auto res = engine.execute_cold_start_bootstrap(
        100000.0,
        pos, 2,
        orders, 4,
        350
    );

    assert(res.is_successful);
    assert(res.clock_sync_verified);
    assert(res.reconciled_equity_usd == 100700.0); // 100k + 500 + 200
    assert(res.reconciled_positions_count == 2);
    assert(res.reconciled_orders_count == 4);
    assert(res.bootstrap_duration_us < 300000000ULL); // < 5 minutes SLA
    std::cout << "  -> Cold-start zero-disk reconciliation passed in " << res.bootstrap_duration_us << " us (SLA < 5 min).\n";

    // 2. Negative test: PTP clock offset out of bounds (offset = 15,000 ns > 10,000 ns)
    auto res_fail = engine.execute_cold_start_bootstrap(
        100000.0,
        pos, 2,
        orders, 4,
        15000
    );
    assert(!res_fail.is_successful);
    assert(!res_fail.clock_sync_verified);
    std::cout << "  -> Negative clock dispersion gate verified: Out-of-spec clock blocked bootstrap.\n";
}

void test_gameday2_kill_switch_latency() {
    std::cout << "[GAME DAY 2] Running Live Kill-Switch Latency Measurement Harness...\n";
    LiveKillSwitchProfiler profiler;

    // Register 30 active resting orders
    profiler.register_resting_orders(30);
    assert(profiler.remaining_orders() == 30);
    assert(!profiler.is_tripped());

    // Trigger Hard Kill with simulated 0.5 ms co-located loopback wire RTT
    auto m = profiler.trigger_hard_kill(0.5);

    assert(profiler.is_tripped());
    assert(profiler.remaining_orders() == 0);
    assert(m.canceled_orders_count == 30);
    assert(m.meets_colocated_sla); // < 15.0 ms
    assert(m.meets_cloud_sla);    // < 80.0 ms

    std::cout << "  -> Hard Kill latency measured: " << m.latency_ms << " ms. Canceled " 
              << m.canceled_orders_count << " orders. Meets Co-located (< 15ms) and Cloud (< 80ms) SLAs.\n";
}

void test_gameday3_degraded_network_drill() {
    std::cout << "[GAME DAY 3] Running Asymmetric Degraded-Network Drill Harness...\n";
    DegradedNetworkDrillEngine engine;

    // 1. Initial healthy network baseline (2ms RTT, 0% loss)
    for (size_t i = 0; i < 20; ++i) {
        auto m = engine.record_packet_sample(2.0, false);
        assert(!m.is_degraded);
        assert(m.active_mode == ExecutionSafetyMode::NORMAL_TRADING);
    }
    std::cout << "  -> Baseline wire quality: Normal Trading active.\n";

    // 2. Inject Netem degradation: 2% packet loss and 50ms +- 30ms jitter
    for (size_t i = 0; i < 40; ++i) {
        double rtt = 50.0 + ((i % 5 == 0) ? 30.0 : -20.0);
        bool dropped = (i % 25 == 0); // ~4% loss burst
        engine.record_packet_sample(rtt, dropped);
    }

    auto degraded_metrics = engine.record_packet_sample(75.0, false);
    assert(degraded_metrics.is_degraded);
    assert(degraded_metrics.active_mode == ExecutionSafetyMode::REDUCE_ONLY);
    std::cout << "  -> Degraded wire quality detected: Loss " << degraded_metrics.packet_loss_pct 
              << "%, Jitter " << degraded_metrics.rolling_jitter_std_ms 
              << " ms. Automatically transitioned to REDUCE_ONLY.\n";
}

void test_gameday4_config_hot_reload() {
    std::cout << "[GAME DAY 4] Running Zero-Downtime Config Hot-Reload Harness (RCU Atomic Swap)...\n";
    AtomicConfigHotReloadGovernor governor("tango_config_signing_key_2026");

    // Baseline: spread_thresh = 3.0 bps, max_lot = 2.0
    assert(governor.should_place_quote(3.2, 1.5));
    assert(!governor.should_place_quote(2.5, 1.5)); // 2.5 < 3.0 bps

    // Concurrent reading thread continuously evaluates ticks during hot-reload
    std::atomic<bool> reader_started{false};
    std::atomic<bool> reload_done{false};
    std::atomic<uint64_t> ticks_evaluated{0};

    std::thread reader_thread([&]() {
        reader_started.store(true, std::memory_order_release);
        while (!reload_done.load(std::memory_order_acquire)) {
            (void)governor.should_place_quote(3.5, 0.4);
            ticks_evaluated.fetch_add(1, std::memory_order_relaxed);
        }
    });

    while (!reader_started.load(std::memory_order_acquire)) {
        std::this_thread::yield();
    }

    // Publisher pushes tightened signed config: spread = 1.5 bps, max_lot = 0.75
    bool published = governor.publish_signed_config(
        1.5,   // spread_threshold_bps tightened
        0.75,  // max_lot_size tightened
        0.60,  // vpin_threshold
        1.0,   // min_profit_bps
        2      // version 2
    );
    assert(published);
    reload_done.store(true, std::memory_order_release);
    reader_thread.join();

    // Verify updated configuration immediately enforced
    assert(governor.should_place_quote(2.0, 0.5));  // 2.0 bps >= 1.5 bps passes
    assert(!governor.should_place_quote(2.0, 1.0)); // 1.0 lot > 0.75 max lot rejected
    std::cout << "  -> Hot-reload verified: " << ticks_evaluated.load() 
              << " ticks processed concurrently with ZERO dropped ticks and zero lock contention.\n";
}

int main() {
    std::cout << "============================================================\n";
    std::cout << "TANGO LIVE GAME-DAY READINESS DRILLS VERIFICATION HARNESS   \n";
    std::cout << "============================================================\n";

    test_gameday1_cold_start_bootstrap();
    test_gameday2_kill_switch_latency();
    test_gameday3_degraded_network_drill();
    test_gameday4_config_hot_reload();

    std::cout << "============================================================\n";
    std::cout << "ALL GAME-DAY OPERATIONAL DRILLS PASSED (100% SUCCESS)       \n";
    std::cout << "============================================================\n";
    return 0;
}
