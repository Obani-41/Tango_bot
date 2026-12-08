"""
Unit & Integration Tests for Features Borrowed from VNPY (VeighNa)
Verifies:
1. Active Pre-Trade Velocity & Cancellation Risk Guard
2. High-Frequency Synthetic Spread Arbitrage Engine with Legging Protection
3. Vectorized Micro-Bar Generator & Rolling NumPy Indicator Buffer
4. Formulaic Micro-Alphas (Kakushadze 101 Alphas for Crypto)
"""

import time
import pytest
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from tango.risk.pre_trade_risk_guard import PreTradeRiskGuard
from tango.strategies.synthetic_spread_engine import SyntheticSpreadEngine, LeggingState
from tango.core.micro_bar_generator import MicroBarGenerator, MicroBar, RollingBarBuffer
from tango.strategies.formulaic_micro_alphas import FormulaicMicroAlphaEngine
from tango.core.insights import InsightDirection


# -----------------------------------------------------------------------------
# 1. Pre-Trade Velocity & Risk Guard Tests
# -----------------------------------------------------------------------------
def test_pre_trade_risk_guard():
    guard = PreTradeRiskGuard(
        max_orders_per_second=5,
        max_cancellation_ratio=Decimal("0.75"),
        min_orders_for_cancel_check=4,
        max_order_notional_pct=Decimal("0.20"),  # 20% max
        duplicate_window_seconds=0.050,
    )
    equity = Decimal("100.00")

    # 1. Valid order passes
    res = guard.validate_order(
        symbol="BTC/USDT",
        side="buy",
        order_type="limit",
        price=Decimal("10.00"),
        quantity=Decimal("1.0"),  # Notional $10 <= $20 allowed
        account_equity=equity,
    )
    assert res.passed

    # 2. Duplicate order rejection (within 50ms)
    res_dup = guard.validate_order(
        symbol="BTC/USDT",
        side="buy",
        order_type="limit",
        price=Decimal("10.00"),
        quantity=Decimal("1.0"),
        account_equity=equity,
    )
    assert not res_dup.passed
    assert res_dup.rejection_code == "DUPLICATE_ORDER"

    # 3. Notional limit breach
    res_notional = guard.validate_order(
        symbol="BTC/USDT",
        side="buy",
        order_type="limit",
        price=Decimal("30.00"),
        quantity=Decimal("1.0"),  # Notional $30 > $20 max
        account_equity=equity,
    )
    assert not res_notional.passed
    assert res_notional.rejection_code == "EXCEEDS_MAX_NOTIONAL"

    # 4. Cancellation ratio throttle
    guard.record_cancellation()
    guard.record_cancellation()
    guard.record_cancellation()
    # Now 3 cancels out of 1 submitted = 300% > 75%
    # Submit more to cross min_orders_for_cancel_check (4)
    guard._total_orders_submitted = 4
    guard._total_orders_cancelled = 4
    res_cancel = guard.validate_order(
        symbol="ETH/USDT",
        side="buy",
        order_type="market",
        price=Decimal("0"),
        quantity=Decimal("5.0"),
        account_equity=equity,
    )
    assert not res_cancel.passed
    assert res_cancel.rejection_code == "CANCELLATION_RATIO_BREACH"


# -----------------------------------------------------------------------------
# 2. Synthetic Spread Arbitrage Engine Tests
# -----------------------------------------------------------------------------
def test_synthetic_spread_engine():
    engine = SyntheticSpreadEngine(
        spread_name="BTC_SPOT_PERP",
        symbol_a="BTC/USDT",
        symbol_b="BTC/PERP",
        multiplier_a=Decimal("1.0"),
        multiplier_b=Decimal("1.0"),
        target_spread_entry=Decimal("10.0"),  # $10 entry spread
    )

    # Leg A: Bid 60020, Ask 60025
    # Leg B: Bid 60000, Ask 60005
    book = engine.update_quotes(
        bid_a=Decimal("60020.00"),
        ask_a=Decimal("60025.00"),
        vol_bid_a=Decimal("5.0"),
        vol_ask_a=Decimal("5.0"),
        bid_b=Decimal("60000.00"),
        ask_b=Decimal("60005.00"),
        vol_bid_b=Decimal("5.0"),
        vol_ask_b=Decimal("5.0"),
    )

    # Spread Bid = 60020 - 60005 = 15.00
    # Spread Ask = 60025 - 60000 = 25.00
    assert book.bid_price == Decimal("15.00")
    assert book.ask_price == Decimal("25.00")
    assert book.mid_price == Decimal("20.00")

    # Evaluate entry signal: spread bid (15.00) >= target (10.00) -> SELL SPREAD
    should_enter, side, price = engine.evaluate_entry_signal()
    assert should_enter
    assert side == "SELL_SPREAD"

    # Simulate Leg B passive fill -> triggers immediate Leg A hedge requirement
    sym_a, hedge_qty = engine.on_passive_order_fill(filled_qty=Decimal("0.5"))
    assert sym_a == "BTC/USDT"
    assert hedge_qty == Decimal("0.5")
    assert engine.state == LeggingState.PASSIVE_FILLED_HEDGING_ACTIVE

    # Simulate Leg A completion
    engine.on_active_order_fill()
    assert engine.state == LeggingState.HEDGED_COMPLETE

    # Simulate Leg A failure and safety unwind trigger
    engine.state = LeggingState.PASSIVE_FILLED_HEDGING_ACTIVE
    engine.passive_filled_qty = Decimal("0.5")
    unwind_sym, action, unwind_qty = engine.trigger_safety_unwind()
    assert unwind_sym == "BTC/PERP"
    assert action == "MARKET_UNWIND"
    assert unwind_qty == Decimal("0.5")
    assert engine.state == LeggingState.UNWIND_PROTECTION


# -----------------------------------------------------------------------------
# 3. Micro-Bar Generator & Rolling NumPy Indicator Buffer Tests
# -----------------------------------------------------------------------------
def test_micro_bar_generator_and_buffer():
    bars_collected = []
    generator = MicroBarGenerator(
        symbol="BTC/USDT",
        interval_seconds=1,
        on_bar_callback=lambda b: bars_collected.append(b),
    )

    t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    # Ticks within second 0
    generator.update_tick(Decimal("100.00"), Decimal("1.0"), t0)
    generator.update_tick(Decimal("105.00"), Decimal("2.0"), t0 + timedelta(milliseconds=200))
    generator.update_tick(Decimal("98.00"), Decimal("1.0"), t0 + timedelta(milliseconds=500))

    # Tick crossing into second 1 -> emits completed bar for second 0
    bar_0 = generator.update_tick(Decimal("102.00"), Decimal("1.0"), t0 + timedelta(seconds=1, milliseconds=10))
    assert bar_0 is not None
    assert bar_0.open_price == Decimal("100.00")
    assert bar_0.high_price == Decimal("105.00")
    assert bar_0.low_price == Decimal("98.00")
    assert bar_0.close_price == Decimal("98.00")
    assert bar_0.volume == Decimal("4.0")

    # Verify rolling buffer calculations
    buf = RollingBarBuffer(size=10)
    for i in range(10):
        b = MicroBar(
            symbol="BTC/USDT",
            timestamp=t0 + timedelta(seconds=i),
            interval_seconds=1,
            open_price=Decimal(str(100 + i)),
            high_price=Decimal(str(102 + i)),
            low_price=Decimal(str(99 + i)),
            close_price=Decimal(str(101 + i)),
            volume=Decimal("10.0"),
        )
        buf.update_bar(b)

    assert buf.inited
    sma_5 = buf.sma(period=5)
    assert 105.0 < sma_5 < 112.0
    vwap_val = buf.vwap(period=5)
    assert vwap_val > 0
    mid, upper, lower = buf.bollinger_bands(period=5)
    assert upper > mid > lower
    atr_val = buf.atr(period=5)
    assert atr_val == 3.0  # (102+i) - (99+i) = 3.0


# -----------------------------------------------------------------------------
# 4. Formulaic Micro-Alphas Tests
# -----------------------------------------------------------------------------
def test_formulaic_micro_alphas():
    engine = FormulaicMicroAlphaEngine(symbol="BTC/USDT")
    buf = RollingBarBuffer(size=20)
    t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    # Populate 15 bars with an upward trend
    for i in range(15):
        b = MicroBar(
            symbol="BTC/USDT",
            timestamp=t0 + timedelta(seconds=i),
            interval_seconds=1,
            open_price=Decimal(str(100 + i)),
            high_price=Decimal(str(110 + i)),
            low_price=Decimal(str(100 + i)),
            close_price=Decimal(str(109 + i)),  # Strong close near high (Alpha 101 thrust)
            volume=Decimal(str(10 + i * 5)),
        )
        buf.update_bar(b)

    # 1. Test Alpha #101
    insight_101 = engine.evaluate_alpha_101(buf)
    assert insight_101 is not None
    assert insight_101.direction == InsightDirection.UP
    assert insight_101.confidence >= Decimal("0.80")

    # 2. Test Alpha #12
    insight_12 = engine.evaluate_alpha_12(buf)
    # Price increased on volume increase -> signal is negative (reversion fade)
    assert insight_12 is not None

    # 3. Test Alpha #41
    insight_41 = engine.evaluate_alpha_41(buf)
    assert insight_41 is not None
