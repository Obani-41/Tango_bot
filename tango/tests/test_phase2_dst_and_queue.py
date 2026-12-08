"""
Unit Tests for Phase 2: Boundary Queued Callbacks and Deterministic Virtual Clock (DST).
"""

import pytest
import asyncio
from tango.pipeline.execution_router import (
    EventPriority,
    QueuedEvent,
    BoundaryEventQueue,
    DeterministicVirtualClock,
    NormalizedTick,
    SignalIntent,
    SimulatedParityExecutionAdapter,
    UnifiedExecutionRouter,
)
from tango.risk.compounding_risk_manager import (
    CompoundingLadderRiskManager,
    InstrumentSpec,
    ExecutionStage,
)
from tango.risk.correlation_engine import DynamicCorrelationEngine


class TestBoundaryEventQueue:
    @pytest.mark.anyio
    async def test_priority_ordering(self):
        queue = BoundaryEventQueue()
        execution_order = []

        queue.enqueue(
            priority=EventPriority.NORMAL,
            event_type="TICK",
            payload="normal_1",
            callback=lambda p: execution_order.append(p),
        )
        queue.enqueue(
            priority=EventPriority.HIGH,
            event_type="HALT",
            payload="high_circuit_breaker",
            callback=lambda p: execution_order.append(p),
        )
        queue.enqueue(
            priority=EventPriority.MEDIUM,
            event_type="FILL",
            payload="medium_bracket_fill",
            callback=lambda p: execution_order.append(p),
        )

        assert queue.pending_count == 3
        dispatched = await queue.dispatch_boundary()
        assert dispatched == 3
        assert queue.pending_count == 0

        # HIGH (1) -> MEDIUM (2) -> NORMAL (3)
        assert execution_order == [
            "high_circuit_breaker",
            "medium_bracket_fill",
            "normal_1",
        ]

    @pytest.mark.anyio
    async def test_fifo_ordering_within_same_priority(self):
        queue = BoundaryEventQueue()
        execution_order = []

        queue.enqueue(
            priority=EventPriority.NORMAL,
            event_type="TICK_A",
            payload="A",
            callback=lambda p: execution_order.append(p),
        )
        queue.enqueue(
            priority=EventPriority.NORMAL,
            event_type="TICK_B",
            payload="B",
            callback=lambda p: execution_order.append(p),
        )
        queue.enqueue(
            priority=EventPriority.NORMAL,
            event_type="TICK_C",
            payload="C",
            callback=lambda p: execution_order.append(p),
        )

        await queue.dispatch_boundary()
        assert execution_order == ["A", "B", "C"]


class TestDeterministicVirtualClock:
    def test_clock_advancement(self):
        clock = DeterministicVirtualClock(start_time_ms=1000)
        assert clock.now_ms() == 1000

        clock.advance_to(1500)
        assert clock.now_ms() == 1500

        # Advancing to an earlier time does not move clock backward
        clock.advance_to(1200)
        assert clock.now_ms() == 1500

        clock.advance_by(500)
        assert clock.now_ms() == 2000


class TestFastForwardReplayDST:
    @pytest.mark.anyio
    async def test_fast_forward_replay_throughput(self):
        rm = CompoundingLadderRiskManager(
            initial_capital=100.0,
            stage=ExecutionStage.LIVE_PARITY,
        )
        spec = InstrumentSpec(
            symbol="1000PEPEUSDT",
            exchange="binance",
            min_equity_required=25.0,
            max_leverage=10.0,
            min_qty=1.0,
            qty_step=1.0,
            min_notional=5.0,
        )
        rm.register_instrument(spec)

        corr = DynamicCorrelationEngine()
        adapter = SimulatedParityExecutionAdapter(
            risk_manager=rm,
            latency_ms=95,
        )
        router = UnifiedExecutionRouter(
            risk_manager=rm,
            correlation_engine=corr,
            execution_adapter=adapter,
        )

        # Generate 1,000 synthetic ticks spaced 100ms apart (representing 100 seconds of market time)
        ticks = []
        base_price = 0.012000
        for i in range(1000):
            price = base_price + (i % 20) * 0.000010
            ticks.append(
                NormalizedTick(
                    symbol="1000PEPEUSDT",
                    exchange="binance",
                    timestamp_ms=1700000000000 + (i * 100),
                    bid=price,
                    ask=price + 0.000002,
                    last_price=price + 0.000001,
                    volume=500.0,
                )
            )

        # Simple test scalper that buys once early
        order_fired = False
        async def sample_scalper(tick, bar):
            nonlocal order_fired
            if not order_fired and tick.timestamp_ms >= 1700000002000:
                order_fired = True
                return SignalIntent(
                    symbol="1000PEPEUSDT",
                    exchange="binance",
                    direction=1,
                    entry_price=tick.ask,
                    stop_loss=tick.ask * 0.98,
                    take_profit=tick.ask * 1.01,
                    win_rate=0.55,
                    reward_to_risk=2.0,
                )
            return None

        router.register_strategy(sample_scalper)

        # Fast forward replay through virtual time machine
        result = await router.replay_ticks_fast(ticks)

        assert result["ticks_processed"] == 1000
        assert result["elapsed_seconds"] < 1.0  # Finished in under 1 second!
        assert result["ticks_per_second"] > 1000.0
        assert router.virtual_clock.now_ms() == ticks[-1].timestamp_ms
