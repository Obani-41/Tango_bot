"""
Unit tests for Quantitative Backtest-to-Live Parity & Drift Auditor.
Verifies:
1. Shadow Paper Execution Mode (FIFO queue matching via FastShadowMatcher).
2. Markout Analysis (100ms, 500ms, 2s, 10s post-fill metrics).
3. Latency Sensitivity Curve (0ms, 1ms, 5ms, 15ms, 50ms).
4. Deterministic Replay Diffing (100.00% bit-for-bit parity).
"""

import pytest
from tango.core.fast_core import ShadowMatcher
from tango.backtest.parity_auditor import (
    MarkoutAnalyzer,
    LatencySensitivityProfiler,
    DeterministicReplayVerifier,
)


def test_shadow_paper_execution_fifo_queue():
    """Verifies that in Shadow Mode, limit orders fill ONLY when trade prints cross queue position."""
    matcher = ShadowMatcher()

    # Place resting buy order #101 at $67,450 for 0.5 BTC with 1.0 BTC queue ahead
    matcher.add_order(order_id=101, side=1, price=67450.0, quantity=0.5, current_queue_volume=1.0)

    # Trade 1: Taker sell at $67,450 for 0.6 BTC -> consumes 0.6 BTC of volume ahead, remaining 0.4
    matcher.on_trade(trade_price=67450.0, trade_qty=0.6, trade_side=-1)
    status1 = matcher.get_order_status(101)
    assert status1["filled_qty"] == 0.0
    assert pytest.approx(status1["volume_ahead"], abs=1e-4) == 0.4
    assert not status1["is_filled"]

    # Trade 2: Taker sell at $67,450 for 0.9 BTC -> consumes remaining 0.4 ahead and fills all 0.5 of our order!
    matcher.on_trade(trade_price=67450.0, trade_qty=0.9, trade_side=-1)
    status2 = matcher.get_order_status(101)
    assert pytest.approx(status2["filled_qty"], abs=1e-4) == 0.5
    assert status2["is_filled"]


def test_markout_analysis_toxic_adverse_selection():
    """Verifies 100ms, 500ms, 2s, 10s markout calculations and adverse selection detection."""
    analyzer = MarkoutAnalyzer()

    # Fill 1: Good fill (Maker Buy at 67450.0, price rises to 67455.0 after 100ms)
    analyzer.record_fill(
        fill_id="fill_1",
        symbol="BTCUSDT",
        side="BUY",
        fill_price=67450.0,
        fill_qty=1.0,
        fill_timestamp_ms=1000.0,
    )

    # Fill 2: Adverse fill (Maker Buy at 67450.0, toxic seller dumps and mid drops to 67440.0)
    analyzer.record_fill(
        fill_id="fill_2",
        symbol="BTCUSDT",
        side="BUY",
        fill_price=67450.0,
        fill_qty=1.0,
        fill_timestamp_ms=2000.0,
    )

    # Price updates at t = 1150ms (+150ms after fill 1)
    analyzer.evaluate_mid_price_update("BTCUSDT", current_mid=67455.0, current_timestamp_ms=1150.0)

    # Price updates at t = 2150ms (+150ms after fill 2)
    analyzer.evaluate_mid_price_update("BTCUSDT", current_mid=67440.0, current_timestamp_ms=2150.0)

    # Full horizons at t = 13000ms
    analyzer.evaluate_mid_price_update("BTCUSDT", current_mid=67460.0, current_timestamp_ms=13000.0)

    metrics = analyzer.compute_summary_metrics()
    assert "100ms" in metrics
    assert metrics["100ms"]["sample_count"] == 2
    # One fill had positive markout (+5.0 USD), one fill had negative markout (-10.0 USD)
    assert metrics["100ms"]["toxic_ratio"] == 0.5


def test_latency_sensitivity_profiler():
    """Verifies strategy alpha decay across +0ms, +1ms, +5ms, +15ms, +50ms delays."""
    profiler = LatencySensitivityProfiler()

    # High-frequency signal generated at t = 100ms
    signals = [
        {
            "timestamp_ms": 100.0,
            "side": "BUY",
            "target_price": 67450.0,
            "exit_price": 67455.0,
            "qty": 1.0,
        }
    ]

    # Market tick stream moving fast
    market_ticks = [
        {"timestamp_ms": 100.0, "bid": 67449.5, "ask": 67450.0}, # +0ms: perfect fill at 67450.0 (+5 PnL)
        {"timestamp_ms": 101.0, "bid": 67450.0, "ask": 67450.5}, # +1ms: fill at 67450.5 (+4.5 PnL)
        {"timestamp_ms": 105.0, "bid": 67452.0, "ask": 67452.5}, # +5ms: fill at 67452.5 (+2.5 PnL)
        {"timestamp_ms": 115.0, "bid": 67454.5, "ask": 67455.0}, # +15ms: fill at 67455.0 (0.0 PnL, break-even)
        {"timestamp_ms": 150.0, "bid": 67457.0, "ask": 67457.5}, # +50ms: fill at 67457.5 (-2.5 PnL, negative!)
    ]

    profile = profiler.profile_strategy_latency(signals, market_ticks)
    curve = profile["curve"]

    assert curve["0ms"]["realized_pnl"] == 5.0
    assert curve["1ms"]["realized_pnl"] == 4.5
    assert curve["5ms"]["realized_pnl"] == 2.5
    assert curve["15ms"]["realized_pnl"] == 0.0
    assert curve["50ms"]["realized_pnl"] == -2.5
    assert profile["break_even_latency_ms"] == 15.0


def test_deterministic_replay_diffing_100_percent():
    """Verifies that offline backtest replay matches live session trace 100.00% bit-for-bit."""
    live_trace = [
        {"timestamp_ms": 100.5, "symbol": "BTCUSDT", "side": "BUY", "price": 67450.25, "qty": 0.05, "status": "FILLED"},
        {"timestamp_ms": 250.2, "symbol": "BTCUSDT", "side": "SELL", "price": 67453.75, "qty": 0.05, "status": "FILLED"},
    ]

    replay_trace = [
        {"timestamp_ms": 100.5, "symbol": "BTCUSDT", "side": "BUY", "price": 67450.25, "qty": 0.05, "status": "FILLED"},
        {"timestamp_ms": 250.2, "symbol": "BTCUSDT", "side": "SELL", "price": 67453.75, "qty": 0.05, "status": "FILLED"},
    ]

    is_exact, match_pct, diffs = DeterministicReplayVerifier.diff_execution_traces(live_trace, replay_trace)
    assert is_exact is True
    assert match_pct == 100.0
    assert len(diffs) == 0

    # Test discrepancy detection
    mutated_replay = [
        {"timestamp_ms": 100.5, "symbol": "BTCUSDT", "side": "BUY", "price": 67450.25, "qty": 0.05, "status": "FILLED"},
        {"timestamp_ms": 250.2, "symbol": "BTCUSDT", "side": "SELL", "price": 67453.80, "qty": 0.05, "status": "FILLED"}, # Drifted price
    ]
    is_exact2, match_pct2, diffs2 = DeterministicReplayVerifier.diff_execution_traces(live_trace, mutated_replay)
    assert is_exact2 is False
    assert len(diffs2) == 1
    assert "field 'price'" in diffs2[0]
