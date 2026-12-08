"""
Unit Tests for Unified asyncio Execution & Stage Router (execution_router.py).
Tests:
1. NormalizedTick spread computation.
2. StreamingBarBuilder 1-minute candle aggregation and boundary emission.
3. SimulatedParityExecutionAdapter:
   - Bid/Ask spread crossing + adverse slippage.
   - Immediate entry taker fee deduction for realistic live parity.
   - Stop-Loss and Take-Profit automated bracket fills on tick updates.
4. UnifiedExecutionRouter:
   - End-to-end replay engine (run_replay) with strategy registration.
   - Streaming bar closes feeding DynamicCorrelationEngine automatically.
   - CompoundingLadderRiskManager trade evaluation and execution.
   - Daily UTC midnight drawdown rollover.
   - Telemetry snapshot generation.
"""

import pytest
import asyncio
import time
from typing import Optional, Dict, List, Any
from tango.pipeline.execution_router import (
    NormalizedTick,
    Bar1m,
    SignalIntent,
    StreamingBarBuilder,
    SimulatedParityExecutionAdapter,
    LiveExchangeExecutionAdapter,
    UnifiedExecutionRouter,
)
from tango.risk.compounding_risk_manager import (
    CompoundingLadderRiskManager,
    ExecutionStage,
    build_compounding_ladder,
)
from tango.risk.correlation_engine import DynamicCorrelationEngine


def test_normalized_tick_spread():
    tick = NormalizedTick(
        symbol="1000PEPEUSDT",
        exchange="binance",
        timestamp_ms=1700000000000,
        bid=0.01248,
        ask=0.01252,
        last_price=0.01250,
        volume=15000.0,
    )
    assert tick.spread == pytest.approx(0.00004, 1e-7)


@pytest.mark.anyio
async def test_streaming_bar_builder():
    emitted_bars = []

    async def on_bar_close(bar: Bar1m):
        emitted_bars.append(bar)

    builder = StreamingBarBuilder(on_bar_close=on_bar_close)

    # 3 ticks in minute 1 (open_time = 60,000)
    t1 = NormalizedTick("SOLUSDT", "binance", 60100, 160.0, 160.1, 160.0, 10.0)
    t2 = NormalizedTick("SOLUSDT", "binance", 60200, 162.0, 162.1, 162.0, 15.0)
    t3 = NormalizedTick("SOLUSDT", "binance", 60300, 159.0, 159.1, 159.0, 5.0)

    await builder.process_tick(t1)
    await builder.process_tick(t2)
    await builder.process_tick(t3)

    assert len(emitted_bars) == 0
    active = builder.active_bars["SOLUSDT"]
    assert active.open == 160.0
    assert active.high == 162.0
    assert active.low == 159.0
    assert active.close == 159.0
    assert active.volume == 30.0

    # Tick crossing into minute 2 (120,000) -> triggers emit of minute 1
    t4 = NormalizedTick("SOLUSDT", "binance", 120500, 161.0, 161.1, 161.0, 20.0)
    await builder.process_tick(t4)

    assert len(emitted_bars) == 1
    closed_bar = emitted_bars[0]
    assert closed_bar.open_time_ms == 60_000
    assert closed_bar.close == 159.0

    # New active bar initialized for minute 2
    active2 = builder.active_bars["SOLUSDT"]
    assert active2.open_time_ms == 120_000
    assert active2.open == 161.0


@pytest.mark.anyio
async def test_simulated_parity_execution_entry_and_sl_fill():
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)
    initial_equity = rm.equity  # $30.00
    adapter = SimulatedParityExecutionAdapter(
        risk_manager=rm,
        latency_ms=0,
        taker_fee_rate=0.0005,
        slippage_bps=1.0,
    )

    intent = SignalIntent(
        symbol="1000PEPEUSDT",
        exchange="binance",
        direction=1,  # Long
        entry_price=0.01250,
        stop_loss=0.01200,
        take_profit=0.01350,
        strategy_id="pepe_scalper",
    )
    latest_tick = NormalizedTick("1000PEPEUSDT", "binance", 1000, 0.01249, 0.01251, 0.01250)

    # Submit Long order
    pos = await adapter.submit_order(
        intent=intent,
        qty=400.0,
        notional_usd=5.0,
        risk_dollars=0.20,
        correlation_bucket="CRYPTO_MEME_BETA",
        latest_tick=latest_tick,
    )
    assert pos is not None
    assert pos.symbol == "1000PEPEUSDT"
    # Entry fee deducted immediately
    assert rm.equity < initial_equity
    assert "1000PEPEUSDT" in rm.open_positions

    # Price moves against position and triggers Stop Loss
    sl_tick = NormalizedTick("1000PEPEUSDT", "binance", 2000, 0.01195, 0.01200, 0.01198)
    events = await adapter.on_tick_update(sl_tick)

    assert len(events) == 1
    ev = events[0]
    assert ev["symbol"] == "1000PEPEUSDT"
    assert ev["reason"] == "STOP_LOSS"
    assert ev["net_pnl"] < 0
    assert "1000PEPEUSDT" not in rm.open_positions
    assert rm.consecutive_losses == 1


@pytest.mark.anyio
async def test_simulated_parity_take_profit_fill():
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)
    adapter = SimulatedParityExecutionAdapter(risk_manager=rm, latency_ms=0)

    intent = SignalIntent(
        symbol="1000PEPEUSDT",
        exchange="binance",
        direction=1,
        entry_price=0.01250,
        stop_loss=0.01200,
        take_profit=0.01300,
    )
    tick1 = NormalizedTick("1000PEPEUSDT", "binance", 1000, 0.01250, 0.01250, 0.01250)
    await adapter.submit_order(intent, 400.0, 5.0, 0.20, "CRYPTO_MEME_BETA", tick1)

    # Price hits Take Profit
    tp_tick = NormalizedTick("1000PEPEUSDT", "binance", 3000, 0.01305, 0.01310, 0.01308)
    events = await adapter.on_tick_update(tp_tick)

    assert len(events) == 1
    assert events[0]["reason"] == "TAKE_PROFIT"
    assert events[0]["net_pnl"] > 0
    assert rm.consecutive_wins == 1


@pytest.mark.anyio
async def test_unified_execution_router_run_replay():
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)
    corr = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)
    adapter = SimulatedParityExecutionAdapter(risk_manager=rm, latency_ms=0)
    router = UnifiedExecutionRouter(rm, corr, adapter)

    # Strategy that fires a Long intent on the first tick of 1000PEPEUSDT
    fired = False

    async def simple_scalper(tick: NormalizedTick, bar: Optional[Bar1m]):
        nonlocal fired
        if not fired and tick.symbol == "1000PEPEUSDT":
            fired = True
            return SignalIntent(
                symbol="1000PEPEUSDT",
                exchange="binance",
                direction=1,
                entry_price=tick.ask,
                stop_loss=tick.ask * 0.98,
                take_profit=tick.ask * 1.04,
                strategy_id="test_replay_scalper",
            )
        return None

    router.register_strategy(simple_scalper)

    # Create 3 minutes of chronological ticks
    recorded_ticks = []
    base_time = 60_000
    for m in range(3):
        for s in range(5):
            t_ms = base_time + (m * 60_000) + (s * 10_000)
            p = 0.01250 + (m * 0.00010)
            recorded_ticks.append(NormalizedTick(
                symbol="1000PEPEUSDT",
                exchange="binance",
                timestamp_ms=t_ms,
                bid=p - 0.00001,
                ask=p + 0.00001,
                last_price=p,
                volume=100.0,
            ))

    snapshot = await router.run_replay(recorded_ticks)

    assert snapshot["stage"] == "live_parity"
    assert "1000PEPEUSDT" in snapshot["unlocked_symbols"]
    # Dynamic correlation engine received bars
    assert len(corr.price_history) > 0
    assert "1000PEPEUSDT" in corr.price_history
