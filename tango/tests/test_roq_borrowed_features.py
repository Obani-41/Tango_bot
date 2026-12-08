"""
Unit & Integration Tests for Features Borrowed from Roq Trading Solutions
Verifies:
1. Packet Batching Pipeline (BatchBegin / BatchEnd Debounce)
2. Client-Side Pre-Computed Order ID Generator & O(1) Tracker
3. Atomic Mass Quoting Engine for Two-Sided Market Making
4. Nanosecond Latency Telemetry Profiler & Percentile Analytics
"""

import time
import pytest
from decimal import Decimal

from tango.core.batch_pipeline import BatchDebouncePipeline
from tango.exchanges.precomputed_order_id import PreComputedOrderIdGenerator
from tango.strategies.mass_quote_manager import MassQuoteManager
from tango.core.latency_profiler import LatencyProfiler


# -----------------------------------------------------------------------------
# 1. Packet Batching Pipeline Tests
# -----------------------------------------------------------------------------
def test_batch_debounce_pipeline():
    dispatched_ticks = []

    def on_tick(symbol: str, price: Decimal, volume: Decimal):
        dispatched_ticks.append((symbol, price, volume))

    pipeline = BatchDebouncePipeline(strategy_callback=on_tick)

    # 1. Outside batch: dispatches immediately
    pipeline.update_tick("BTC/USDT", Decimal("60000.00"), Decimal("1.0"))
    assert len(dispatched_ticks) == 1
    assert dispatched_ticks[0][1] == Decimal("60000.00")

    # 2. Inside batch: buffers 5 rapid burst ticks
    pipeline.batch_begin()
    pipeline.update_tick("BTC/USDT", Decimal("60001.00"), Decimal("0.5"))
    pipeline.update_tick("BTC/USDT", Decimal("60002.00"), Decimal("0.8"))
    pipeline.update_tick("BTC/USDT", Decimal("60003.00"), Decimal("1.2"))
    pipeline.update_tick("BTC/USDT", Decimal("60004.00"), Decimal("2.0"))
    pipeline.update_tick("BTC/USDT", Decimal("60005.00"), Decimal("3.0"))  # Final state

    # Callback must NOT have fired during batch
    assert len(dispatched_ticks) == 1

    # End batch: fires once with the latest consolidated tick
    latest = pipeline.batch_end()
    assert latest is not None
    assert latest.price == Decimal("60005.00")
    assert len(dispatched_ticks) == 2
    assert dispatched_ticks[1][1] == Decimal("60005.00")

    # Burst efficiency: 4 redundant ticks eliminated
    assert pipeline.debounced_ticks_count == 4
    assert pipeline.burst_efficiency_ratio > Decimal("0.50")


# -----------------------------------------------------------------------------
# 2. Pre-Computed Client Order ID Tests
# -----------------------------------------------------------------------------
def test_precomputed_order_id():
    gen = PreComputedOrderIdGenerator(prefix="TNG")

    # 1. Generate IDs and check format
    cl_ord_id_1 = gen.compute_client_order_id()
    cl_ord_id_2 = gen.compute_client_order_id()
    assert cl_ord_id_1.startswith("TNG_")
    assert cl_ord_id_1 != cl_ord_id_2

    # 2. Register order before wire dispatch
    ref = gen.register_order(
        client_order_id=cl_ord_id_1,
        symbol="BTC/USDT",
        side="BUY",
        price=Decimal("60000.00"),
        quantity=Decimal("0.05"),
    )
    assert gen.active_order_count == 1
    assert ref.client_order_id == cl_ord_id_1

    # 3. Match execution report in O(1)
    matched = gen.match_execution_report(cl_ord_id_1)
    assert matched is not None
    assert matched.price == Decimal("60000.00")

    # 4. Complete order
    completed = gen.complete_order(cl_ord_id_1)
    assert completed is not None
    assert gen.active_order_count == 0


# -----------------------------------------------------------------------------
# 3. Atomic Mass Quoting Engine Tests
# -----------------------------------------------------------------------------
def test_mass_quote_manager():
    manager = MassQuoteManager(
        symbol="BTC/USDT",
        num_levels=3,
        tick_size=Decimal("0.50"),
    )

    fair = Decimal("60000.00")
    half_spread = Decimal("2.00")
    base_lot = Decimal("0.01")

    # Generate 3-level two-sided ladder
    pkg = manager.generate_ladder(fair, half_spread, base_lot)
    assert pkg.total_levels == 6
    assert len(pkg.bids) == 3
    assert len(pkg.asks) == 3

    # Level 1 checks:
    # Bid 1: 60000 - 2 = 59998
    # Ask 1: 60000 + 2 = 60002
    assert pkg.bids[0].price == Decimal("59998.00")
    assert pkg.asks[0].price == Decimal("60002.00")
    assert pkg.bids[0].quantity == Decimal("0.01")

    # Level 2 checks:
    # Offset = 2 + (1 * 2 * 0.50) = 3.00
    # Bid 2: 59997, Ask 2: 60003
    assert pkg.bids[1].price == Decimal("59997.00")
    assert pkg.asks[1].price == Decimal("60003.00")
    assert pkg.bids[1].quantity == Decimal("0.02")

    # Verify exchange batch payload format
    payload = pkg.to_exchange_batch_payload()
    assert len(payload) == 6
    assert payload[0]["side"] == "BUY"
    assert payload[3]["side"] == "SELL"

    # Verify cancel payload
    cancel = manager.generate_cancel_payload()
    assert cancel["action"] == "CANCEL_ALL_QUOTES"
    assert cancel["symbol"] == "BTC/USDT"


# -----------------------------------------------------------------------------
# 4. Nanosecond Latency Telemetry Profiler Tests
# -----------------------------------------------------------------------------
def test_latency_profiler():
    profiler = LatencyProfiler(max_samples=100)

    for i in range(20):
        trace = profiler.start_trace(f"trace_{i}")
        q_start = time.perf_counter_ns()
        # Simulated microsecond delay
        profiler.record_queue_transit(trace, q_start)

        strat_start = time.perf_counter_ns()
        profiler.record_strategy_eval(trace, strat_start)

        profiler.complete_trace(trace, exchange_ack_ns=500_000)  # 500us simulated network ACK

    assert profiler.sample_count == 20
    percentiles = profiler.compute_percentiles()

    assert "p50_us" in percentiles
    assert "p90_us" in percentiles
    assert "p99_us" in percentiles
    assert percentiles["max_us"] >= 0.0
