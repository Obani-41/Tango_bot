"""
Unit & Integration Tests for Section 3: OMS & Fail-Safe Resilience.
Verifies:
1. Deterministic Idempotent Client Order IDs (C++ and Python)
2. Monotonic State Machine Reconciliation & Out-of-Order Execution Reports
3. Sub-Microsecond Token-Bucket Rate Limiter & OTR Protection
4. Exchange-Side Dead-Man's Switch (countdownCancelAll / cancelAllAfter)
5. Hard Pre-Trade Risk Guards in C++ Layer (Fat-Finger, Drawdown, Sizing, Velocity)
6. Graceful Shutdown & Emergency Flatten Routine
"""

import asyncio
import time
import pytest
from decimal import Decimal

from tango.core.enums import ExchangeId, OrderSide, OrderType, OrderStatus, ExecutionMode
from tango.core.models import Order, Position
from tango.core.fast_core import (
    generate_client_order_id_fast,
    pre_trade_risk_check_fast,
    is_native_accelerated,
)
from tango.exchanges.precomputed_order_id import PreComputedOrderIdGenerator
from tango.exchanges.rate_limiter import ExchangeRateLimiter
from tango.exchanges.binance_adapter import BinanceAdapter
from tango.exchanges.gateway import MultiExchangeGateway
from tango.risk.pre_trade_risk_guard import PreTradeRiskGuard
from tango.storage.repository import Repository
from tango.storage.db import init_db


@pytest.fixture
def repo(tmp_path):
    db_file = tmp_path / "test_oms.db"
    init_db(str(db_file))
    return Repository(str(db_file))


# -----------------------------------------------------------------------------
# 1. Idempotent Client Order IDs
# -----------------------------------------------------------------------------
def test_deterministic_idempotent_order_ids():
    # 1. Native C++ Generator
    cl_id_1 = generate_client_order_id_fast("TNG", session_id=0x42)
    cl_id_2 = generate_client_order_id_fast("TNG", session_id=0x42)

    assert cl_id_1.startswith("TNG_0042_")
    assert cl_id_2.startswith("TNG_0042_")
    assert cl_id_1 != cl_id_2
    assert len(cl_id_1) <= 36  # Strictly adheres to Binance 36-char limit

    # 2. PreComputedOrderIdGenerator
    gen = PreComputedOrderIdGenerator(prefix="TNG")
    id_a = gen.compute_client_order_id()
    id_b = gen.compute_client_order_id()
    assert id_a != id_b
    assert id_a.startswith("TNG_")

    # 3. Idempotent re-registration check: duplicate registration preserves exact metadata
    ref1 = gen.register_order(id_a, "BTC/USDT", "BUY", Decimal("67000.00"), Decimal("0.05"))
    ref2 = gen.match_execution_report(id_a)
    assert ref1 == ref2
    assert ref2.client_order_id == id_a


# -----------------------------------------------------------------------------
# 2. Monotonic State Machine & Out-of-Order Execution Reports
# -----------------------------------------------------------------------------
def test_monotonic_state_machine_and_out_of_order_execution():
    order = Order(
        client_order_id="ORD_1001",
        symbol="BTC/USDT",
        side=OrderSide.LONG,
        order_type=OrderType.LIMIT,
        quantity=Decimal("0.10"),
        price=Decimal("67000.00"),
        status=OrderStatus.PENDING_CREATE,
    )

    # 1. Normal transition: PENDING_CREATE -> OPEN
    assert order.update_status(OrderStatus.OPEN)
    assert order.status == OrderStatus.OPEN

    # 2. Out-of-order scenario: FILLED arrives immediately (e.g. fast taker match)
    assert order.update_status(OrderStatus.FILLED, filled_qty=Decimal("0.10"), fill_price=Decimal("67000.00"))
    assert order.status == OrderStatus.FILLED
    assert order.filled_quantity == Decimal("0.10")

    # 3. Stale delayed OPEN or NEW confirmation arrives later: MUST BE REJECTED
    rejected = order.update_status(OrderStatus.OPEN)
    assert not rejected, "Stale OPEN must not overwrite terminal FILLED state"
    assert order.status == OrderStatus.FILLED, "Status must remain FILLED"

    # 4. Stale delayed PARTIALLY_FILLED arrives: MUST BE REJECTED
    rejected_partial = order.update_status(OrderStatus.PARTIALLY_FILLED, filled_qty=Decimal("0.05"))
    assert not rejected_partial
    assert order.status == OrderStatus.FILLED
    assert order.filled_quantity == Decimal("0.10")


def test_repository_out_of_order_db_persistence(repo):
    order = Order(
        client_order_id="CL_ORD_TEST_OOO",
        symbol="BTC/USDT",
        side=OrderSide.LONG,
        order_type=OrderType.LIMIT,
        quantity=Decimal("0.05"),
        price=Decimal("67000.00"),
        status=OrderStatus.OPEN,
    )
    repo.save_order(order)

    # Fill report arrives first in DB
    order.status = OrderStatus.FILLED
    order.filled_quantity = Decimal("0.05")
    order.avg_fill_price = Decimal("67000.00")
    repo.save_order(order)

    saved = repo.get_order("CL_ORD_TEST_OOO")
    assert saved.status == OrderStatus.FILLED

    # Late arriving "OPEN" packet from exchange attempt to save
    late_order = Order(
        client_order_id="CL_ORD_TEST_OOO",
        symbol="BTC/USDT",
        side=OrderSide.LONG,
        order_type=OrderType.LIMIT,
        quantity=Decimal("0.05"),
        price=Decimal("67000.00"),
        status=OrderStatus.OPEN,
    )
    repo.save_order(late_order)

    # Database must still reflect FILLED, not corrupted back to OPEN
    saved_after = repo.get_order("CL_ORD_TEST_OOO")
    assert saved_after.status == OrderStatus.FILLED
    assert saved_after.filled_quantity == Decimal("0.05")


# -----------------------------------------------------------------------------
# 3. Sub-Microsecond Token Bucket Rate Limiter & OTR Protection
# -----------------------------------------------------------------------------
def test_rate_limiter_local_throttling_and_otr():
    limiter = ExchangeRateLimiter(
        exchange_id="binance",
        max_weight_per_min=1200,
        max_orders_per_sec=10,
        max_otr_ratio=20.0,
    )

    # Initial state
    assert not limiter.is_otr_danger()
    assert limiter.current_otr == 0.0

    # Simulate 18 order placements + 18 cancellations with only 1 fill
    for _ in range(18):
        limiter._total_orders_placed += 1
        limiter.record_cancel()
    limiter.record_fill()

    # OTR = (18 + 18) / 1 = 36.0 > 20.0 * 0.85 (17.0)
    assert limiter.is_otr_danger()
    assert limiter.current_otr == 36.0

    # 429 trigger test
    limiter.trigger_429_backoff(retry_after_sec=0.1)
    metrics = limiter.metrics
    assert metrics["in_backoff"]
    assert metrics["consecutive_rate_limits"] == 1


# -----------------------------------------------------------------------------
# 4. Exchange-Side Dead-Man's Switch (countdownCancelAll)
# -----------------------------------------------------------------------------
def test_binance_dead_man_switch():
    async def _run():
        adapter = BinanceAdapter(testnet=True)
        await adapter.connect()

        # Set countdown timer for BTCUSDT (10,000ms = 10 seconds)
        res = await adapter.set_countdown_cancel_all("BTCUSDT", countdown_ms=10000)
        assert res["symbol"] == "BTCUSDT"
        assert res["countdownTime"] == 10000
        assert res["status"] == "ACTIVE"

        # Start heartbeat supervisor
        adapter.start_dead_man_switch(["BTCUSDT"], countdown_ms=10000)
        assert adapter._dead_man_switch_active
        assert "BTCUSDT" in adapter._dead_man_switch_timers

        # Let heartbeat run one cycle
        await asyncio.sleep(0.05)

        # Disconnect stops dead-man's switch cleanly
        await adapter.disconnect()
        assert not adapter._dead_man_switch_active
        assert len(adapter._dead_man_switch_timers) == 0

    asyncio.run(_run())


# -----------------------------------------------------------------------------
# 5. Hard Pre-Trade Risk Guards in C++ Layer
# -----------------------------------------------------------------------------
def test_cpp_hard_pre_trade_risk_guards():
    equity = 30.0
    mid = 67000.0

    # 1. Normal valid order passes
    passed, reason = pre_trade_risk_check_fast(
        account_equity=equity,
        order_price=67000.0,
        order_qty=0.0001,  # Notional ~$6.70 (within 25% max $7.50)
        mid_price=mid,
        strategy_stage=4,
        daily_realized_loss=0.0,
    )
    assert passed
    assert reason == "APPROVED"

    # 2. Stage gate failure (stage < 4)
    passed, reason = pre_trade_risk_check_fast(
        account_equity=equity,
        order_price=67000.0,
        order_qty=0.0001,
        mid_price=mid,
        strategy_stage=3,  # Live-Parity Demo, not Live
    )
    assert not passed
    assert "STAGE_GATE_LOCKED" in reason

    # 3. Minimum notional failure (< $5.00)
    passed, reason = pre_trade_risk_check_fast(
        account_equity=equity,
        order_price=67000.0,
        order_qty=0.00005,  # Notional ~$3.35 < $5.00
        mid_price=mid,
        strategy_stage=4,
    )
    assert not passed
    assert "MIN_NOTIONAL_BREACH" in reason

    # 4. Maximum order notional breach (> 25% of equity = $7.50)
    passed, reason = pre_trade_risk_check_fast(
        account_equity=equity,
        order_price=67000.0,
        order_qty=0.0002,  # Notional ~$13.40 > $7.50
        mid_price=mid,
        strategy_stage=4,
    )
    assert not passed
    assert "EXCEEDS_MAX_NOTIONAL" in reason

    # 5. Fat-finger price deviation (> 200 bps = 2.0%)
    passed, reason = pre_trade_risk_check_fast(
        account_equity=equity,
        order_price=71000.0,  # ~5.9% above mid-price
        order_qty=0.0001,
        mid_price=mid,
        strategy_stage=4,
    )
    assert not passed
    assert "FAT_FINGER_PRICE_DEVIATION" in reason

    # 6. Daily drawdown circuit breaker (loss >= 3% = $0.90)
    passed, reason = pre_trade_risk_check_fast(
        account_equity=equity,
        order_price=67000.0,
        order_qty=0.0001,
        mid_price=mid,
        strategy_stage=4,
        daily_realized_loss=1.20,  # $1.20 > $0.90 max daily loss
    )
    assert not passed
    assert "DAILY_DRAWDOWN_LIMIT_BREACH" in reason


# -----------------------------------------------------------------------------
# 6. Graceful Shutdown & Emergency Flatten Routine
# -----------------------------------------------------------------------------
def test_graceful_shutdown_and_emergency_flatten():
    async def _run():
        gateway = MultiExchangeGateway(testnet=True)
        await gateway.start()

        binance_adapter = gateway.get_adapter(ExchangeId.BINANCE)

        # Place two resting limit orders
        order1 = Order(
            client_order_id="TEST_LIMIT_1",
            symbol="BTC/USDT",
            side=OrderSide.LONG,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"),
            price=Decimal("60000.00"),
            exchange=ExchangeId.BINANCE,
        )
        order2 = Order(
            client_order_id="TEST_LIMIT_2",
            symbol="ETH/USDT",
            side=OrderSide.SHORT,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.10"),
            price=Decimal("3800.00"),
            exchange=ExchangeId.BINANCE,
        )
        await gateway.submit_order(order1)
        await gateway.submit_order(order2)

        assert len(binance_adapter._open_orders) == 2

        # Open a long position
        pos_order = Order(
            client_order_id="TEST_POS_BUY",
            symbol="BTC/USDT",
            side=OrderSide.LONG,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.05"),
            exchange=ExchangeId.BINANCE,
            price=Decimal("67000.00"),
        )
        await gateway.submit_order(pos_order)
        positions = await gateway.get_all_positions()
        assert len(positions) >= 1
        btc_pos = next(p for p in positions if p.symbol == "BTC/USDT")
        assert btc_pos.quantity == Decimal("0.05")

        # Emergency Halt with Flatten:
        res = await gateway.emergency_halt(flatten=True, reason="UNIT_TEST_EMERGENCY_PANIC")
        assert res["halted"]
        assert res["canceled_orders_count"] == 2
        assert res["liquidated_positions_count"] >= 1
        assert len(binance_adapter._open_orders) == 0

        # Verify position is flattened (zero quantity)
        positions_after = await gateway.get_all_positions()
        assert len(positions_after) == 0

        await gateway.stop()

    asyncio.run(_run())
