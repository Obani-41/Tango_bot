"""
Unit & Integration Tests for Features Adapted from Hummingbot
============================================================
Tests:
1. HangingOrdersTracker: maker pair conversion, distance and age pruning, fill resolution.
2. MovingPriceBand: dynamic corridors, ceiling/floor validation, falling knife protection.
3. TripleBarrierController: López de Prado barriers (Take Profit, Stop Loss, Time Limit, Trailing Stop).
4. WeightedApiThrottler: multi-pool capacity tracking, endpoint weights, sliding window decay.
"""

import asyncio
from decimal import Decimal
import pytest
import time

from tango.strategies.hanging_orders_tracker import HangingOrdersTracker
from tango.risk.moving_price_band import MovingPriceBand
from tango.strategies.triple_barrier_controller import (
    TripleBarrierConfig,
    TripleBarrierController,
)
from tango.core.weighted_api_throttler import WeightedApiThrottler


def test_hanging_orders_tracker():
    tracker = HangingOrdersTracker(
        symbol="BTC/USDT",
        max_order_age_sec=30.0,
        max_distance_pct=Decimal("0.01"),  # 1.0%
    )

    t0 = 1000.0
    # 1. Register a maker pair (Buy @ 60,000, Sell @ 60,200)
    tracker.register_pair(
        pair_id="pair_1",
        buy_order_id="b_1",
        sell_order_id="s_1",
        buy_price=Decimal("60000.0"),
        sell_price=Decimal("60200.0"),
        quantity=Decimal("0.001"),
        timestamp=t0,
    )
    assert len(tracker.active_proposals) == 1
    assert len(tracker.active_hanging_orders) == 0

    # 2. Buy fills at t0 + 2 -> Sell converts into a hanging order
    hanging = tracker.on_order_filled(
        order_id="b_1",
        fill_price=Decimal("60000.0"),
        fill_qty=Decimal("0.001"),
        timestamp=t0 + 2.0,
    )
    assert hanging is not None
    assert hanging.order_id == "s_1"
    assert hanging.side == "SELL"
    assert len(tracker.active_hanging_orders) == 1
    assert len(tracker.active_proposals) == 0

    # 3. Market moves slightly to 60,100 (distance = |60200 - 60100|/60100 = ~0.16% < 1.0%)
    cancels = tracker.process_tick(current_mid_price=Decimal("60100.0"), current_timestamp=t0 + 5.0)
    assert len(cancels) == 0
    assert len(tracker.active_hanging_orders) == 1

    # 4. Market crashes to 59,000 (distance = |60200 - 59000|/59000 = ~2.03% > 1.0%)
    # Distance pruning triggers cancellation to prevent capital tie-up in adverse drift
    cancels = tracker.process_tick(current_mid_price=Decimal("59000.0"), current_timestamp=t0 + 10.0)
    assert len(cancels) == 1
    assert cancels[0] == ("s_1", "MAX_DISTANCE_EXCEEDED")
    assert len(tracker.active_hanging_orders) == 0

    # 5. Register pair 2, trigger age-based expiry
    tracker.register_pair(
        pair_id="pair_2",
        buy_order_id="b_2",
        sell_order_id="s_2",
        buy_price=Decimal("58900.0"),
        sell_price=Decimal("59100.0"),
        quantity=Decimal("0.001"),
        timestamp=t0 + 20.0,
    )
    # Sell fills -> Buy converts to hanging order
    tracker.on_order_filled("s_2", Decimal("59100.0"), Decimal("0.001"), timestamp=t0 + 22.0)
    assert len(tracker.active_hanging_orders) == 1

    # Advance time past 30.0s max order age (creation was t0 + 22.0 -> age at t0 + 55.0 is 33s)
    cancels_age = tracker.process_tick(current_mid_price=Decimal("59000.0"), current_timestamp=t0 + 55.0)
    assert len(cancels_age) == 1
    assert cancels_age[0] == ("b_2", "MAX_AGE_EXCEEDED")
    assert len(tracker.active_hanging_orders) == 0


def test_moving_price_band():
    band = MovingPriceBand(
        symbol="BTC/USDT",
        price_floor_pct=Decimal("-0.015"),  # -1.5%
        price_ceiling_pct=Decimal("0.015"), # +1.5%
        refresh_interval_sec=120.0,
        initial_price=Decimal("50000.0"),
    )

    assert band.is_enabled
    assert band.reference_price == Decimal("50000.0")
    assert band.price_floor == Decimal("49250.0")  # 50,000 * 0.985
    assert band.price_ceiling == Decimal("50750.0") # 50,000 * 1.015

    # 1. Valid orders within corridor
    ok_buy, reason_buy = band.validate_order(side="BUY", order_price=Decimal("50200.0"))
    assert ok_buy
    assert reason_buy == "PASSED"

    ok_sell, reason_sell = band.validate_order(side="SELL", order_price=Decimal("49500.0"))
    assert ok_sell
    assert reason_sell == "PASSED"

    # 2. Reject Buy exceeding ceiling (buying at the euphoria top)
    bad_buy, reason_bad_buy = band.validate_order(side="BUY", order_price=Decimal("51000.0"))
    assert not bad_buy
    assert "BUY_EXCEEDS_CEILING" in reason_bad_buy

    # 3. Reject Sell below floor (dumping at panic wick bottom)
    bad_sell, reason_bad_sell = band.validate_order(side="SELL", order_price=Decimal("49000.0"))
    assert not bad_sell
    assert "SELL_BELOW_FLOOR" in reason_bad_sell

    # 4. Falling Knife Guard: Market price crashed below floor -> all buys blocked
    falling_knife, knife_reason = band.validate_order(
        side="BUY",
        order_price=Decimal("49100.0"),
        current_market_price=Decimal("48900.0"),
    )
    assert not falling_knife
    assert "MARKET_BELOW_FLOOR_CRASH_GUARD" in knife_reason

    # 5. Price clamping
    clamped_buy = band.clamp_price(side="BUY", target_price=Decimal("52000.0"))
    assert clamped_buy == Decimal("50750.0")

    clamped_sell = band.clamp_price(side="SELL", target_price=Decimal("48000.0"))
    assert clamped_sell == Decimal("49250.0")


def test_triple_barrier_controller():
    cfg = TripleBarrierConfig(
        take_profit_bps=Decimal("20.0"),               # +0.20%
        stop_loss_bps=Decimal("15.0"),                 # -0.15%
        time_limit_sec=45.0,                           # 45 seconds
        trailing_stop_activation_bps=Decimal("12.0"),  # +12 bps activates trailing
        trailing_stop_delta_bps=Decimal("5.0"),        # 5 bps retracement
    )
    controller = TripleBarrierController(config=cfg)

    t0 = 5000.0
    entry = Decimal("60000.0")

    # 1. Test Stop Loss
    pos_sl = controller.open_position("pos_1", "BTC/USDT", "LONG", entry, Decimal("0.001"), timestamp=t0)
    # Price drops to 59,900: loss is (59900 - 60000)/60000 * 10000 = -16.67 bps <= -15.0 bps
    exit_sl = controller.evaluate_tick("pos_1", current_price=Decimal("59900.0"), current_timestamp=t0 + 5.0)
    assert exit_sl is not None
    assert exit_sl.exit_reason == "STOP_LOSS"
    assert exit_sl.pnl_bps < Decimal("-15.0")
    assert pos_sl.is_closed

    # 2. Test Take Profit
    pos_tp = controller.open_position("pos_2", "BTC/USDT", "LONG", entry, Decimal("0.001"), timestamp=t0)
    # Price rises to 60,150: gain is (60150 - 60000)/60000 * 10000 = +25.0 bps >= +20.0 bps
    exit_tp = controller.evaluate_tick("pos_2", current_price=Decimal("60150.0"), current_timestamp=t0 + 10.0)
    assert exit_tp is not None
    assert exit_tp.exit_reason == "TAKE_PROFIT"
    assert exit_tp.pnl_bps >= Decimal("20.0")
    assert pos_tp.is_closed

    # 3. Test Time Limit Decay
    pos_time = controller.open_position("pos_3", "BTC/USDT", "LONG", entry, Decimal("0.001"), timestamp=t0)
    # Price hovers with tiny gain (+5 bps), but time advances to t0 + 46.0s (> 45.0s)
    exit_time = controller.evaluate_tick("pos_3", current_price=Decimal("60030.0"), current_timestamp=t0 + 46.0)
    assert exit_time is not None
    assert exit_time.exit_reason == "TIME_LIMIT"
    assert exit_time.holding_time_sec >= 45.0
    assert pos_time.is_closed

    # 4. Test Trailing Stop
    pos_trail = controller.open_position("pos_4", "BTC/USDT", "LONG", entry, Decimal("0.001"), timestamp=t0)
    # Tick 1: Price rises to 60,090 (+15.0 bps) -> breaches activation threshold (12.0 bps)
    no_exit = controller.evaluate_tick("pos_4", current_price=Decimal("60090.0"), current_timestamp=t0 + 2.0)
    assert no_exit is None
    assert pos_trail.trailing_active

    # Tick 2: Price pushes to peak 60,105 (+17.5 bps)
    no_exit_2 = controller.evaluate_tick("pos_4", current_price=Decimal("60105.0"), current_timestamp=t0 + 3.0)
    assert no_exit_2 is None

    # Tick 3: Price retraces back to 60,065 (+10.83 bps). Retracement = 17.5 - 10.83 = 6.67 bps >= 5.0 bps
    exit_trail = controller.evaluate_tick("pos_4", current_price=Decimal("60065.0"), current_timestamp=t0 + 4.0)
    assert exit_trail is not None
    assert exit_trail.exit_reason == "TRAILING_STOP"
    assert exit_trail.pnl_bps > Decimal("10.0")  # Locked in positive gain!
    assert pos_trail.is_closed


@pytest.mark.anyio
async def test_weighted_api_throttler():
    throttler = WeightedApiThrottler()

    # 1. Define custom pools
    throttler.add_pool("ip_weight", capacity=10, time_window_sec=1.0)
    throttler.add_pool("order_rate", capacity=3, time_window_sec=1.0)

    # 2. Configure endpoint consumption
    throttler.configure_endpoint("/api/v3/order", {"ip_weight": 1, "order_rate": 1})
    throttler.configure_endpoint("/api/v3/cancelAll", {"ip_weight": 8, "order_rate": 0})

    t0 = 2000.0
    # Submit 3 orders: consumes 3 IP weight, 3 order tokens
    assert throttler.acquire("/api/v3/order", timestamp=t0)
    assert throttler.acquire("/api/v3/order", timestamp=t0)
    assert throttler.acquire("/api/v3/order", timestamp=t0)

    # 4th order fails because order_rate capacity (3) is exhausted
    assert not throttler.can_proceed("/api/v3/order", timestamp=t0)
    assert not throttler.acquire("/api/v3/order", timestamp=t0)

    # Advance time window by 1.1 seconds -> capacity completely resets
    t1 = t0 + 1.1
    assert throttler.can_proceed("/api/v3/order", timestamp=t1)
    assert throttler.acquire("/api/v3/order", timestamp=t1)

    # Cancel All consumes 8 IP weight
    assert throttler.acquire("/api/v3/cancelAll", timestamp=t1)
    # Total IP weight used: 1 + 8 = 9 out of 10.
    # Another cancelAll needs 8 weight: 9 + 8 = 17 > 10 -> rejected!
    assert not throttler.can_proceed("/api/v3/cancelAll", timestamp=t1)

    # Status check
    status = throttler.get_pool_status("ip_weight", timestamp=t1)
    assert status["capacity"] == 10
    assert status["used"] == 9
    assert status["remaining"] == 1

    # Async wait and acquire with quick time window
    throttler.add_pool("fast_pool", capacity=1, time_window_sec=0.05)
    throttler.configure_endpoint("/fast", {"fast_pool": 1})

    assert throttler.acquire("/fast")
    assert not throttler.can_proceed("/fast")

    # Awaiting frees up after 0.06s
    acquired = await throttler.wait_and_acquire("/fast", timeout_sec=1.0, poll_interval_sec=0.01)
    assert acquired
