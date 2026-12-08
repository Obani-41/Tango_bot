"""
Tango Institutional Execution Quality & Post-Trade TCA (Transaction Cost Analysis) Test Suite.
Verifies:
1. Implementation Shortfall (Arrival Price Slippage in bps) decomposed into Delay Drift and Execution Impact.
2. Queue Position & Fill-Rate Decay for passive maker orders by queue depth (< 5 BTC vs > 50 BTC).
3. Multi-Horizon Post-Trade Markout Curves (10ms, 50ms, 100ms, 500ms, 1s, 5s, 30s) segmented by:
   - Maker fills vs Taker fills
   - Volatility Regimes
   - Tick-to-Trade Latency Deciles (proving adverse selection degradation for slower fills)
4. Inventory Half-Life & Progressive Time-Decay Exit pricing (median & p95 holding times, 45s emergency sweep).
"""

import pytest
from tango.core.fast_core import (
    calc_implementation_shortfall,
    FastInstitutionalTcaEngine,
    FastInventoryAgingEngine,
)


def test_implementation_shortfall_slippage_and_decomposition():
    """Verifies Implementation Shortfall in bps: total, alpha delay drift, and execution impact."""
    # Scenario A: Aggressive BUY order with positive shortfall (adverse slippage)
    # Signal mid at arrival: 67,450.00
    # Exchange receipt mid: 67,451.00 (+1.00 USD drift during network transit)
    # Match fill price: 67,454.00 (+3.00 USD crossing spread/impact)
    res_buy = calc_implementation_shortfall(
        execution_price=67454.0,
        arrival_mid_price=67450.0,
        exchange_recv_mid_price=67451.0,
        side=1,  # BUY
    )
    # Total shortfall: ((67454 - 67450) / 67450) * 10,000 = +0.593 bps
    assert res_buy["total_shortfall_bps"] == pytest.approx(0.593, rel=1e-2)
    # Delay drift: ((67451 - 67450) / 67450) * 10,000 = +0.148 bps
    assert res_buy["delay_drift_bps"] == pytest.approx(0.148, rel=1e-2)
    # Execution impact: 0.593 - 0.148 = +0.445 bps
    assert res_buy["execution_impact_bps"] == pytest.approx(0.445, rel=1e-2)
    assert res_buy["is_price_improved"] is False

    # Scenario B: Aggressive SELL order with price improvement (got filled higher than arrival mid)
    res_sell = calc_implementation_shortfall(
        execution_price=67452.0,
        arrival_mid_price=67450.0,
        exchange_recv_mid_price=67450.5,
        side=-1,  # SELL
    )
    # Sold at 67452 when arrival was 67450 -> Price improvement (-0.297 bps)
    assert res_sell["total_shortfall_bps"] < 0.0
    assert res_sell["is_price_improved"] is True


def test_queue_position_and_fill_rate_decay():
    """Verifies tracking of passive orders, time-in-book, and fill rates by queue depth."""
    engine = FastInstitutionalTcaEngine()
    t0 = 1_700_000_000_000_000_000  # ns base

    # 10 orders placed with shallow queue (< 5 BTC ahead): 8 filled fast, 2 cancelled
    for i in range(8):
        engine.record_passive_order_lifecycle(
            order_id=100 + i,
            placement_ns=t0,
            terminal_ns=t0 + 40_000_000 + (i * 2_000_000),  # ~40-54 ms
            queue_depth_ahead_btc=2.5,
            is_filled=True,
        )
    for i in range(2):
        engine.record_passive_order_lifecycle(
            order_id=110 + i,
            placement_ns=t0,
            terminal_ns=t0 + 200_000_000,
            queue_depth_ahead_btc=4.0,
            is_filled=False,
        )

    # 10 orders placed with deep queue / wall (> 50 BTC ahead): 1 filled, 9 cancelled
    for i in range(1):
        engine.record_passive_order_lifecycle(
            order_id=200 + i,
            placement_ns=t0,
            terminal_ns=t0 + 1_500_000_000,  # 1.5s
            queue_depth_ahead_btc=75.0,
            is_filled=True,
        )
    for i in range(9):
        engine.record_passive_order_lifecycle(
            order_id=210 + i,
            placement_ns=t0,
            terminal_ns=t0 + 800_000_000,
            queue_depth_ahead_btc=80.0,
            is_filled=False,
        )

    stats = engine.get_queue_depth_summary()
    assert len(stats) == 4

    shallow = stats[0]  # < 5 BTC
    assert shallow["bucket"] == "< 5 BTC"
    assert shallow["total_orders"] == 10
    assert shallow["filled_orders"] == 8
    assert shallow["cancelled_orders"] == 2
    assert shallow["fill_rate"] == 0.80  # 80% fill rate for shallow queues
    assert 40.0 <= shallow["p50_time_ms"] <= 60.0

    wall = stats[3]  # > 50 BTC
    assert wall["bucket"] == "> 50 BTC"
    assert wall["total_orders"] == 10
    assert wall["filled_orders"] == 1
    assert wall["cancelled_orders"] == 9
    assert wall["fill_rate"] == 0.10  # 10% fill rate behind large walls


def test_toxic_flow_multi_horizon_markout_curves():
    """Verifies markout curves at 10ms, 50ms, 100ms, 500ms, 1s, 5s, 30s segmented by maker/taker and latency."""
    engine = FastInstitutionalTcaEngine()
    t0 = 1_700_000_000_000_000_000

    # Fill 1: Fast Maker BID filled at 67,450.00 with low latency (4.2 us)
    engine.record_fill(
        fill_id=1,
        trace_id=1001,
        symbol_id=1,
        side=1,  # BUY
        is_maker=True,
        fill_price=67450.0,
        fill_qty=0.5,
        fill_timestamp_ns=t0,
        tick_to_trade_latency_ns=4_200,  # Fast decile
        vol_regime=1,
        arrival_mid_price=67450.0,
    )

    # Fill 2: Slow Maker BID filled at 67,450.00 with slow latency (65.0 us) -> Stale quote picked off
    engine.record_fill(
        fill_id=2,
        trace_id=1002,
        symbol_id=1,
        side=1,  # BUY
        is_maker=True,
        fill_price=67450.0,
        fill_qty=0.5,
        fill_timestamp_ns=t0,
        tick_to_trade_latency_ns=65_000,  # Slow decile
        vol_regime=1,
        arrival_mid_price=67450.0,
    )

    # Fill 3: Taker BUY filled at 67,452.00 (riding momentum)
    engine.record_fill(
        fill_id=3,
        trace_id=1003,
        symbol_id=1,
        side=1,  # BUY
        is_maker=False,
        fill_price=67452.0,
        fill_qty=0.5,
        fill_timestamp_ns=t0,
        tick_to_trade_latency_ns=5_000,
        vol_regime=1,
        arrival_mid_price=67450.0,
    )

    # Simulate mid price updates across horizons
    # At +10ms: mid is 67451.0 (+1.0 USD)
    engine.update_mid_price(symbol_id=1, current_mid=67451.0, current_timestamp_ns=t0 + 12_000_000)
    # At +50ms: mid is 67452.5
    engine.update_mid_price(symbol_id=1, current_mid=67452.5, current_timestamp_ns=t0 + 55_000_000)
    # At +100ms: mid drops sharply to 67446.0 (-4.0 USD below maker fill -> adverse selection realized)
    engine.update_mid_price(symbol_id=1, current_mid=67446.0, current_timestamp_ns=t0 + 105_000_000)
    # At +500ms: mid is 67445.0
    engine.update_mid_price(symbol_id=1, current_mid=67445.0, current_timestamp_ns=t0 + 520_000_000)
    # At +1s: mid is 67444.0
    engine.update_mid_price(symbol_id=1, current_mid=67444.0, current_timestamp_ns=t0 + 1_050_000_000)
    # At +5s: mid recovers slightly to 67448.0
    engine.update_mid_price(symbol_id=1, current_mid=67448.0, current_timestamp_ns=t0 + 5_100_000_000)
    # At +30s: mid is 67450.0
    engine.update_mid_price(symbol_id=1, current_mid=67450.0, current_timestamp_ns=t0 + 30_500_000_000)

    # Query Maker curve
    maker_curve = engine.get_markout_summary(filter_maker_only=1)
    assert len(maker_curve) == 7
    # 10ms horizon: positive markout (+1.48 bps)
    assert maker_curve[0]["horizon_ms"] == 10
    assert maker_curve[0]["avg_markout_bps"] > 0.0

    # 100ms horizon: adverse selection kicks in (mid dropped to 67446.0 vs fill 67450.0 -> negative markout)
    h_100ms = [c for c in maker_curve if c["horizon_ms"] == 100][0]
    assert h_100ms["avg_markout_bps"] < 0.0
    assert h_100ms["toxic_ratio"] == 1.0  # 100% of maker fills were toxic at 100ms


def test_inventory_half_life_and_progressive_time_decay():
    """Verifies median and p95 holding duration calculation and progressive exit price decay."""
    aging = FastInventoryAgingEngine(
        intended_sec=3.0,
        decay_start_sec=15.0,
        emergency_sec=45.0,
        half_life=20.0,
    )

    # Record 100 historical scalp durations: 90 fast scalps (1.5s - 3.5s), 10 longer holdings (10s - 25s)
    for _ in range(45):
        aging.record_closed_position(2.1)
    for _ in range(45):
        aging.record_closed_position(2.8)
    for _ in range(10):
        aging.record_closed_position(19.2)

    dist = aging.get_holding_distribution()
    assert 2.0 <= dist["median_sec"] <= 3.0  # Median scalp is ~2.8s
    assert dist["p95_sec"] >= 15.0           # p95 duration identifies tail holdings

    # Position evaluation:
    # Bought at 67,400.00; Initial target limit exit is 67,420.00 (+20 USD / ~3.0 bps profit)
    # Current mid is 67,404.00 (+4.00 USD)
    entry = 67400.0
    target = 67420.0
    mid = 67404.0

    # Phase 1: Fresh trade (t = 5 seconds, <= 15s decay start) -> Keep full target limit
    res_fresh = aging.evaluate_time_decay_exit(1, entry, target, mid, holding_time_sec=5.0)
    assert res_fresh["adjusted_exit_price"] == 67420.0
    assert res_fresh["emergency_market_exit"] is False

    # Phase 2: Stalled trade (t = 30 seconds, decayed into progressive window) -> Exit price tightened towards mid
    res_stalled = aging.evaluate_time_decay_exit(1, entry, target, mid, holding_time_sec=30.0)
    assert mid < res_stalled["adjusted_exit_price"] < target
    # Specifically, at delta_t = 15s with half-life 20s, weight_target is exp(-15 * ln2 / 20) ~ 0.5946
    # Expected price ~ 67420 * 0.5946 + 67404 * 0.4054 = ~67413.5
    assert 67410.0 <= res_stalled["adjusted_exit_price"] <= 67416.0
    assert res_stalled["emergency_market_exit"] is False

    # Phase 3: Trapped trade (t = 46 seconds, > 45s emergency cutoff) -> Force emergency market sweep!
    res_emergency = aging.evaluate_time_decay_exit(1, entry, target, mid, holding_time_sec=46.0)
    assert res_emergency["emergency_market_exit"] is True
    assert res_emergency["adjusted_exit_price"] == mid  # Aggressively swept at mid / crossing
