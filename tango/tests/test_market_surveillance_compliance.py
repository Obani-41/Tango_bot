"""
Package 36 Test Suite: Market-Manipulation Surveillance & Exchange Compliance Guards.
Verifies:
1. Anti-Spoofing & Layering Self-Surveillance (Non-BBO placement & post-opposite-fill rapid cancel).
2. Momentum Ignition & Quote-Stuffing Breaker (min_quote_lifetime_ms enforcement & adverse move exemptions).
3. Cross-Account / Multi-Instance Self-Trade Prevention (STP Group IDs & maker/taker cancel modes).
4. Wash-Trade & Circular Volume Compliance Audit (sub-10ms circular round-trip scanning).
5. Native C++23 verification binary execution.
"""

import subprocess
import pytest
from tango.core.fast_core import (
    AntiSpoofingSurveillanceWrapper,
    QuoteStuffingBreakerWrapper,
    SelfTradePreventionWrapper,
    fast_audit_wash_trades,
)


def test_anti_spoofing_surveillance():
    """Verify detection of passive non-BBO layering canceled rapidly after an opposite-side fill."""
    surv = AntiSpoofingSurveillanceWrapper()

    # Place passive buy order 3 ticks away from touch
    # Best Bid = 65000, Best Ask = 65001, Tick = 1.0 -> Buy at 64997 is 3.0 ticks away
    spoof_id = 9001
    surv.record_placement(
        order_id=spoof_id, strategy_id=1, side=1, price=64997.0, quantity=5.0,
        best_bid=65000.0, best_ask=65001.0, tick_size=1.0, placed_ts_ns=1000000000
    )

    # Execute fill on OPPOSITE side (SELL side fill) 50 ms later
    surv.record_fill(order_id=9002, side=-1, fill_ts_ns=1050000000)

    # Immediately cancel non-BBO buy order 40 ms after opposite fill
    is_ok, lat_ms, reason = surv.evaluate_cancel(order_id=spoof_id, cancel_ts_ns=1090000000)
    assert is_ok is False  # Spoofing violation!
    assert lat_ms == 40.0
    assert "SPOOFING_DETECTED" in reason

    rep = surv.get_report()
    assert rep["is_compliant"] is False
    assert rep["spoofing_patterns_detected"] == 1


def test_quote_stuffing_breaker_min_lifetime():
    """Verify enforcement of 30 ms minimum quote lifetime and exemptions for adverse price moves and kill switches."""
    breaker = QuoteStuffingBreakerWrapper(min_lifetime_ms=30.0)

    insert_ts = 1000000000
    # Register quote
    breaker.register_quote(order_id=1001, strategy_id=1, side=1, price=65000.0, insert_ts_ns=insert_ts)

    # 1. Cancel after 2 ms without adverse move or kill switch -> BLOCKED
    ok1, reason1 = breaker.evaluate_cancel(order_id=1001, cancel_req_ts_ns=insert_ts + 2000000, current_mid=65001.0)
    assert ok1 is False
    assert "BLOCKED_QUOTE_STUFFING" in reason1

    # 2. Cancel after 2 ms with ADVERSE PRICE MOVE (mid dropped to 64999.0) -> PERMITTED
    breaker.register_quote(order_id=1002, strategy_id=1, side=1, price=65000.0, insert_ts_ns=insert_ts)
    ok2, reason2 = breaker.evaluate_cancel(order_id=1002, cancel_req_ts_ns=insert_ts + 2000000, current_mid=64999.0)
    assert ok2 is True
    assert "EXEMPT_ADVERSE_PRICE_MOVE" in reason2

    # 3. Cancel after 2 ms with EMERGENCY KILL-SWITCH -> PERMITTED
    breaker.register_quote(order_id=1003, strategy_id=1, side=1, price=65000.0, insert_ts_ns=insert_ts)
    ok3, reason3 = breaker.evaluate_cancel(
        order_id=1003, cancel_req_ts_ns=insert_ts + 2000000, current_mid=65001.0, is_emergency_kill_switch=True
    )
    assert ok3 is True
    assert "EXEMPT_EMERGENCY_KILL_SWITCH" in reason3

    # 4. Compliant cancel after 35 ms (> 30 ms min lifetime) -> PERMITTED
    breaker.register_quote(order_id=1004, strategy_id=1, side=1, price=65000.0, insert_ts_ns=insert_ts)
    ok4, reason4 = breaker.evaluate_cancel(order_id=1004, cancel_req_ts_ns=insert_ts + 35000000, current_mid=65001.0)
    assert ok4 is True
    assert "COMPLIANT_RESTING_LIFETIME" in reason4


def test_cross_account_stp():
    """Verify pre-trade Self-Trade Prevention (STP) across sub-accounts sharing institutional group ID."""
    # Mode 0 = EXPIRE_MAKER
    stp = SelfTradePreventionWrapper(master_group_id=1001, mode=0)

    # Sub-account A places resting sell order at 65000
    stp.register_resting(
        order_id=5001, sub_account="sub_fast_obi", stp_group_id=1001, side=-1, price=65000.0, quantity=1.0
    )

    # Sub-account B submits crossing buy order at 65005
    safe, conflict_id, action = stp.screen_order(
        incoming_order_id=5002, incoming_sub_account="sub_slow_arb", stp_group_id=1001,
        incoming_side=1, incoming_price=65005.0, incoming_qty=1.0
    )
    assert safe is True
    assert conflict_id == 5001
    assert "STP_EXPIRE_MAKER" in action

    rep = stp.get_report()
    assert rep["is_compliant"] is True
    assert rep["potential_crosses_intercepted"] == 1
    assert rep["public_wash_trades"] == 0


def test_wash_trade_circular_volume_audit():
    """Verify compliance audit detection of sub-10ms circular wash round-trips."""
    # Circular wash trade within 2 ms
    wash_trades = [
        {"trade_id": 1, "strategy_id": 1, "side": "buy", "price": 65000.0, "quantity": 1.0, "timestamp_ns": 1000000000, "symbol": "BTC/USDT"},
        {"trade_id": 2, "strategy_id": 2, "side": "sell", "price": 65000.0, "quantity": 1.0, "timestamp_ns": 1002000000, "symbol": "BTC/USDT"},
    ]
    rep1 = fast_audit_wash_trades(wash_trades, window_ns=10000000)
    assert rep1["is_compliant"] is False
    assert rep1["circular_roundtrips_detected"] == 1
    assert rep1["circular_volume_usd"] == 65000.0

    # Legitimate independent trades (> 500 ms apart)
    legit_trades = [
        {"trade_id": 1, "strategy_id": 1, "side": "buy", "price": 65000.0, "quantity": 1.0, "timestamp_ns": 1000000000, "symbol": "BTC/USDT"},
        {"trade_id": 2, "strategy_id": 2, "side": "sell", "price": 65200.0, "quantity": 1.0, "timestamp_ns": 1600000000, "symbol": "BTC/USDT"},
    ]
    rep2 = fast_audit_wash_trades(legit_trades, window_ns=10000000)
    assert rep2["is_compliant"] is True
    assert rep2["circular_roundtrips_detected"] == 0


def test_native_surveillance_binary():
    """Verify execution of the native C++23 surveillance compliance test binary."""
    proc = subprocess.run(
        ["./tango/cpp/test_market_surveillance_compliance"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert "ALL MARKET SURVEILLANCE & COMPLIANCE CHECKS PASSED" in proc.stdout
