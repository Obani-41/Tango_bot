"""
Unit & Integration Tests for Features Adapted from WonderTrader
==============================================================
Tests:
1. DiffMinImpactExecutionUnit: target position diff, micro-order slicing, passive quoting, timeouts.
2. IntradayPeakDrawdownGuard: high-water mark, profit preservation boundaries, volume throttling, session halts.
3. ActionPolicyManager: order action classification, position lot limits, invariant compliance.
4. FastBinaryTickStorage: binary header, 48-byte struct packing, memory-mapped zero-copy replayer.
"""

from decimal import Decimal
import os
import pytest
import tempfile
import time

from tango.pipeline.diff_execution_unit import DiffMinImpactExecutionUnit
from tango.risk.intraday_drawdown_guard import IntradayPeakDrawdownGuard
from tango.risk.action_policy_manager import ActionPolicyManager
from tango.storage.fast_binary_tick_storage import FastBinaryTickStorage


def test_diff_execution_unit():
    unit = DiffMinImpactExecutionUnit(
        symbol="BTC/USDT",
        max_slice_notional=Decimal("10.00"),
        min_slice_notional=Decimal("5.00"),
        order_timeout_sec=10.0,
    )

    t0 = 1000.0
    bid = Decimal("60000.0")
    ask = Decimal("60010.0")

    # 1. Target = +0.0003 BTC (~$18.00 notional)
    diff = unit.set_target_position(Decimal("0.0003"))
    assert diff == Decimal("0.0003")

    # 2. First tick: should slice ~$10.00 (0.000167 BTC) at passive best bid
    action1 = unit.on_tick(bid_price=bid, ask_price=ask, current_timestamp=t0)
    assert action1 is not None
    assert action1["action"] == "ORDER"
    assert action1["side"] == "BUY"
    assert action1["price"] == bid
    assert action1["quantity"] == Decimal("0.000167")
    order_id_1 = action1["order_id"]

    # Tick 2s later: order is active, no duplicate orders emitted
    assert unit.on_tick(bid_price=bid, ask_price=ask, current_timestamp=t0 + 2.0) is None

    # 3. Fill first slice
    unit.on_order_filled(order_id_1, filled_qty=Decimal("0.000167"), fill_price=bid)
    assert unit.current_position == Decimal("0.000167")
    assert unit.active_order_id is None

    # 4. Next tick: slices remaining 0.000133 BTC (~$7.98 > min $5.00)
    action2 = unit.on_tick(bid_price=bid, ask_price=ask, current_timestamp=t0 + 3.0)
    assert action2 is not None
    assert action2["action"] == "ORDER"
    assert action2["quantity"] == Decimal("0.000133")
    order_id_2 = action2["order_id"]

    # 5. Test timeout cancellation: order sits unfilled past 10s (e.g. at t0 + 15s)
    cancel_action = unit.on_tick(bid_price=bid, ask_price=ask, current_timestamp=t0 + 15.0)
    assert cancel_action is not None
    assert cancel_action["action"] == "CANCEL"
    assert cancel_action["order_id"] == order_id_2
    assert unit.active_order_id is None


def test_intraday_drawdown_guard():
    guard = IntradayPeakDrawdownGuard(
        base_capital=Decimal("30.00"),
        activation_gain_pct=Decimal("0.03"),     # +3% ($0.90) profit activates protection
        max_drawdown_ratio=Decimal("0.25"),       # 25% retracement throttles
        hard_halt_ratio=Decimal("0.50"),          # 50% retracement halts
        throttled_risk_scale=Decimal("0.30"),
    )

    # 1. Starting equity: status NORMAL, scale 1.0
    status, scale = guard.update_balance(Decimal("30.00"))
    assert status == "NORMAL"
    assert scale == Decimal("1.0")

    # 2. Equity gains +$2.00 to $32.00 (profit = $2.00 > $0.90 threshold)
    status, scale = guard.update_balance(Decimal("32.00"))
    assert status == "NORMAL"
    assert scale == Decimal("1.0")
    assert guard.peak_balance == Decimal("32.00")

    # 3. Soft Giveback: Equity drops to $31.40 (Giveback = $0.60 out of $2.00 = 30% >= 25%)
    status, scale = guard.update_balance(Decimal("31.40"))
    assert status == "THROTTLED"
    assert scale == Decimal("0.30")

    # 4. Hard Giveback: Equity drops to $30.90 (Giveback = $1.10 out of $2.00 = 55% >= 50%)
    status, scale = guard.update_balance(Decimal("30.90"))
    assert status == "HALTED"
    assert scale == Decimal("0.0")

    # 5. Once HALTED, it remains halted
    status, scale = guard.update_balance(Decimal("31.00"))
    assert status == "HALTED"
    assert scale == Decimal("0.0")

    # 6. Session reset
    guard.reset_session(opening_balance=Decimal("35.00"))
    assert guard.opening_balance == Decimal("35.00")
    assert guard.status == "NORMAL"
    assert guard.volume_scale == Decimal("1.0")


def test_action_policy_manager():
    mgr = ActionPolicyManager()
    mgr.set_symbol_limits(
        symbol="BTC/USDT",
        max_long_qty=Decimal("0.01"),
        max_short_qty=Decimal("0.01"),
        max_order_qty=Decimal("0.005"),
    )

    # 1. Open Long
    ok, action, reason = mgr.classify_and_validate(
        symbol="BTC/USDT",
        side="BUY",
        quantity=Decimal("0.003"),
        current_long_qty=Decimal("0.0"),
        current_short_qty=Decimal("0.0"),
    )
    assert ok
    assert action == "OPEN_LONG"

    # 2. Open Long exceeding max_long_qty (0.007 existing + 0.004 new = 0.011 > 0.01)
    ok, action, reason = mgr.classify_and_validate(
        symbol="BTC/USDT",
        side="BUY",
        quantity=Decimal("0.004"),
        current_long_qty=Decimal("0.007"),
        current_short_qty=Decimal("0.0"),
    )
    assert not ok
    assert action == "OPEN_LONG"
    assert "exceeds max_long_qty" in reason

    # 2b. Exceeding max_order_qty (0.006 > 0.005)
    ok_ord, action_ord, reason_ord = mgr.classify_and_validate(
        symbol="BTC/USDT",
        side="BUY",
        quantity=Decimal("0.006"),
        current_long_qty=Decimal("0.0"),
        current_short_qty=Decimal("0.0"),
    )
    assert not ok_ord
    assert "exceeds max_order_qty" in reason_ord

    # 3. Close Long (selling from existing long position)
    ok, action, reason = mgr.classify_and_validate(
        symbol="BTC/USDT",
        side="SELL",
        quantity=Decimal("0.002"),
        current_long_qty=Decimal("0.003"),
        current_short_qty=Decimal("0.0"),
    )
    assert ok
    assert action == "CLOSE_LONG"

    # 4. Open Short (selling when current_long is 0)
    ok, action, reason = mgr.classify_and_validate(
        symbol="BTC/USDT",
        side="SELL",
        quantity=Decimal("0.004"),
        current_long_qty=Decimal("0.0"),
        current_short_qty=Decimal("0.0"),
    )
    assert ok
    assert action == "OPEN_SHORT"

    # 5. Close Short (buying from existing short position)
    ok, action, reason = mgr.classify_and_validate(
        symbol="BTC/USDT",
        side="BUY",
        quantity=Decimal("0.004"),
        current_long_qty=Decimal("0.0"),
        current_short_qty=Decimal("0.004"),
    )
    assert ok
    assert action == "CLOSE_SHORT"


def test_fast_binary_tick_storage():
    with tempfile.TemporaryDirectory() as tmpdir:
        storage_file = os.path.join(tmpdir, "btc_ticks.bin")
        storage = FastBinaryTickStorage(file_path=storage_file, symbol="BTC/USDT")

        assert storage.record_count == 0

        # Append single tick
        t0 = 1700000000.0
        count1 = storage.append_tick(
            timestamp=t0,
            bid_price=60000.0,
            ask_price=60005.0,
            mid_price=60002.5,
            volume=1.25,
            spread=5.0,
        )
        assert count1 == 1
        assert storage.record_count == 1

        # Append batch of ticks
        batch = [
            (t0 + 1.0, 60002.0, 60007.0, 60004.5, 0.85, 5.0),
            (t0 + 2.0, 60005.0, 60010.0, 60007.5, 2.10, 5.0),
            (t0 + 3.0, 60004.0, 60009.0, 60006.5, 1.45, 5.0),
        ]
        count2 = storage.append_batch(batch)
        assert count2 == 4
        assert storage.record_count == 4

        # Read all records
        records = storage.read_all()
        assert len(records) == 4
        assert records[0].timestamp == t0
        assert records[0].bid_price == 60000.0
        assert records[1].mid_price == 60004.5
        assert records[2].volume == 2.10

        # Stream records with memory-mapped generator
        streamed = list(storage.stream_ticks())
        assert len(streamed) == 4
        assert streamed[3].ask_price == 60009.0
