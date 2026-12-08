"""
Unit & Integration Tests for Features Borrowed from HftBacktest
Verifies:
1. Microsecond Order Queue Position Simulator with Rigtorp Power-Law Cancellation Model
2. Avellaneda-Stoikov & GLFT Optimal Market Making Engine with Inventory Skewing
3. Asymmetric Wire & Matching Engine Latency Simulator with Cancellation Race Resolution
4. Micro-Capital High-Frequency Grid Scalper Sized for $30 Compounding
"""

import pytest
from decimal import Decimal

from tango.backtest.queue_position_simulator import QueuePositionSimulator
from tango.strategies.avellaneda_stoikov_engine import AvellanedaStoikovEngine
from tango.backtest.asymmetric_latency_model import AsymmetricLatencyModel, LatencyProfile
from tango.strategies.micro_capital_grid_scalper import MicroCapitalGridScalper
from tango.core.insights import InsightDirection


# -----------------------------------------------------------------------------
# 1. Queue Position Simulator Tests
# -----------------------------------------------------------------------------
def test_queue_position_simulator():
    sim = QueuePositionSimulator(power_law_exponent=2.0)

    # 1. Submit order when there is 10.0 BTC resting ahead at price $60,000
    state = sim.on_order_submitted(
        order_id="ORD_001",
        symbol="BTC/USDT",
        side="BUY",
        price=Decimal("60000.00"),
        quantity=Decimal("1.0"),
        current_book_depth_at_price=Decimal("10.0"),
    )
    assert state.front_quantity == Decimal("10.0")
    assert not state.is_filled

    # 2. Market trade of 4.0 BTC occurs -> consumes front queue, does NOT fill our order
    fills = sim.on_market_trade("BTC/USDT", Decimal("60000.00"), Decimal("4.0"))
    assert len(fills) == 0
    assert state.front_quantity == Decimal("6.0")

    # 3. Market depth decrease: cancellations occur in the book (Rigtorp model advances queue)
    sim.on_depth_decrease(
        symbol="BTC/USDT",
        price=Decimal("60000.00"),
        prev_depth=Decimal("15.0"),
        new_depth=Decimal("10.0"),  # 5.0 BTC cancelled
    )
    assert state.front_quantity < Decimal("6.0")

    # 4. Large trade of 10.0 BTC occurs -> consumes remaining front queue AND fills our 1.0 BTC order!
    fills = sim.on_market_trade("BTC/USDT", Decimal("60000.00"), Decimal("10.0"))
    assert len(fills) == 1
    assert fills[0][0] == "ORD_001"
    assert fills[0][1] == Decimal("1.0")
    assert sim.active_order_count == 0


# -----------------------------------------------------------------------------
# 2. Avellaneda-Stoikov & GLFT Market Making Tests
# -----------------------------------------------------------------------------
def test_avellaneda_stoikov_engine():
    engine = AvellanedaStoikovEngine(
        symbol="BTC/USDT",
        risk_aversion_gamma=0.1,
        liquidity_kappa=1.5,
        max_inventory_notional=Decimal("10.00"),
    )

    mid = Decimal("60000.00")

    # 1. Neutral inventory (q = 0)
    quotes_neutral = engine.calculate_quotes(mid_price=mid, current_inventory_qty=Decimal("0.0"))
    assert quotes_neutral.reservation_price == mid
    assert quotes_neutral.optimal_bid < mid < quotes_neutral.optimal_ask

    # 2. Long inventory (q = +0.001 BTC): Reservation price skews downward to discourage more buying
    quotes_long = engine.calculate_quotes(mid_price=mid, current_inventory_qty=Decimal("0.001"))
    assert quotes_long.reservation_price < mid
    assert quotes_long.optimal_bid < quotes_neutral.optimal_bid

    # 3. Inventory threshold trigger: approaches max $10 notional on a $30 account
    insight = engine.evaluate_inventory_insight(mid_price=mid, current_inventory_qty=Decimal("0.0002"))  # $12 > $10
    assert insight is not None
    assert insight.direction == InsightDirection.DOWN  # Directs bot to sell inventory


# -----------------------------------------------------------------------------
# 3. Asymmetric Latency & Cancellation Race Tests
# -----------------------------------------------------------------------------
def test_asymmetric_latency_model():
    model = AsymmetricLatencyModel(LatencyProfile(send_wire_mean_ms=10.0))

    # Test 1: Cancel sent at 100ms arrives at 110ms; Trade hits at 105ms -> TRADE FILLED (cancel too late!)
    success, reason = model.resolve_cancellation_race(
        cancel_submitted_time_ms=100.0,
        trade_executed_time_ms=105.0,
        send_latency_ms=10.0,
    )
    assert not success
    assert "CANCEL_TOO_LATE_ALREADY_FILLED" in reason

    # Test 2: Cancel sent at 100ms arrives at 110ms; Trade hits at 120ms -> CANCEL SUCCESSFUL
    success, reason = model.resolve_cancellation_race(
        cancel_submitted_time_ms=100.0,
        trade_executed_time_ms=120.0,
        send_latency_ms=10.0,
    )
    assert success
    assert "CANCEL_SUCCESSFULLY_ACKNOWLEDGED" in reason


# -----------------------------------------------------------------------------
# 4. Micro-Capital High-Frequency Grid Scalper Tests ($30 Capital)
# -----------------------------------------------------------------------------
def test_micro_capital_grid_scalper():
    grid = MicroCapitalGridScalper(
        symbol="BTC/USDT",
        total_capital=Decimal("30.00"),
        grid_step_bps=Decimal("10.0"),  # 10 bps
    )

    # 1. Verify 5-tier allocation sums to exactly $30.00
    assert sum(grid.DEFAULT_TIERS) == Decimal("30.00")

    # 2. Generate grid rungs around mid $60,000
    rungs = grid.generate_grid_rungs(mid_price=Decimal("60000.00"))
    assert len(rungs) == 5

    # Rung 1 ($3.00 allocation): price is 10 bps below mid
    assert rungs[0].allocated_usd == Decimal("3.00")
    assert rungs[0].price < Decimal("60000.00")
    assert rungs[0].matched_target_price > rungs[0].price

    # 3. Complete roundtrip and verify profit compounding
    profit = grid.record_rung_roundtrip(rung_index=1)
    assert profit > Decimal("0.0")
    assert grid.total_compounded_equity > Decimal("30.00")
