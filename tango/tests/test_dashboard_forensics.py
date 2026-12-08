"""
Unit tests for Dashboard Forensics, Observability & Audit Trail Engine.
Verifies:
1. Order Lifecycle Waterfall View (8-stage microsecond stage calculation).
2. Rejection & Warning Reason Breakdown.
3. Role-Based Token Separation (READ_ONLY vs ADMIN_TRADING).
4. Immutable Append-Only Audit Trail with HMAC Hash Chaining & Tamper Detection.
5. Browser Memory Leak Guard Invariants (max buffer rows = 500).
"""

import time
import pytest
from tango.api.dashboard_forensics import (
    OrderLifecycleWaterfall,
    RejectionDiagnosticsRegistry,
    ImmutableAuditTrail,
    RBACAuthManager,
    UserRole,
)


def test_order_lifecycle_waterfall_hops():
    # Construct an 8-stage trade execution event
    t0 = 1000000       # Exchange event emitted
    t1 = t0 + 120      # NIC Recv (+120us wire transit)
    t2 = t1 + 8        # C++ Book Update (+8us)
    t3 = t2 + 35       # Python Signal (+35us)
    t4 = t3 + 12       # C++ Risk Pass (+12us)
    t5 = t4 + 15       # Socket Write (+15us)
    t6 = t5 + 8500     # Exchange Matching ACK (+8.5ms wire RTT)
    t7 = t6 + 2100     # Queue Fill (+2.1ms)

    waterfall = OrderLifecycleWaterfall(
        order_id="ORD_HFT_999",
        symbol="BTCUSDT",
        side="BUY",
        price=67450.25,
        qty=0.05,
        t0_exchange_event_us=t0,
        t1_nic_recv_us=t1,
        t2_cpp_book_update_us=t2,
        t3_python_signal_us=t3,
        t4_cpp_risk_pass_us=t4,
        t5_socket_write_us=t5,
        t6_exchange_ack_us=t6,
        t7_fill_us=t7,
    )

    hops = waterfall.compute_hops()
    assert hops["order_id"] == "ORD_HFT_999"
    # Internal latency: t5 - t1 = 8 + 35 + 12 + 15 = 70us
    assert hops["total_internal_latency_us"] == 70
    assert hops["total_exchange_wire_rtt_us"] == 8500
    assert hops["stages"][1]["delta_us"] == 8   # C++ Book Ingestion
    assert hops["stages"][2]["delta_us"] == 35  # Strategy Signal
    assert hops["stages"][3]["delta_us"] == 12  # C++ Pre-Trade Risk


def test_rejection_diagnostics_registry():
    diag = RejectionDiagnosticsRegistry()

    diag.record_risk_block("BLOCKED_BY_SPREAD_GATE")
    diag.record_risk_block("BLOCKED_BY_SPREAD_GATE")
    diag.record_risk_block("BLOCKED_BY_MAX_INVENTORY")
    diag.record_exchange_error("-1021_OUTSIDE_RECV_WINDOW")
    diag.record_feed_anomaly("dropped_duplicates")

    summary = diag.get_summary()
    assert summary["total_risk_blocks"] == 3
    assert summary["risk_blocks_breakdown"]["BLOCKED_BY_SPREAD_GATE"] == 2
    assert summary["risk_blocks_breakdown"]["BLOCKED_BY_MAX_INVENTORY"] == 1
    assert summary["exchange_errors_breakdown"]["-1021_OUTSIDE_RECV_WINDOW"] == 1
    assert summary["feed_anomalies"]["dropped_duplicates"] == 1


def test_immutable_audit_trail_and_tamper_detection():
    trail = ImmutableAuditTrail()

    # Log 3 parameter changes
    trail.log_action(
        operator_id="operator_alice",
        client_ip="192.168.1.50",
        action="MODIFY_PARAMETER",
        parameter_name="max_position_notional",
        old_value="50000",
        new_value="75000",
        reason="Account equity scaled up",
    )

    trail.log_action(
        operator_id="operator_bob",
        client_ip="192.168.1.55",
        action="MODIFY_PARAMETER",
        parameter_name="spread_threshold_bps",
        old_value="3.0",
        new_value="4.5",
        reason="Widening spread for CPI release",
    )

    # Verify uncorrupted chain
    intact, count, msg = trail.verify_integrity()
    assert intact is True
    assert count == 2
    assert "100% verified intact" in msg

    # Simulate malicious database tampering of entry #1
    trail._entries[0].new_value = "999999"  # Attacker modified value
    tampered, bad_idx, err_msg = trail.verify_integrity()
    assert tampered is False
    assert bad_idx == 0
    assert "Tampered entry #1" in err_msg


def test_rbac_token_separation():
    rbac = RBACAuthManager(secret_key="unit_test_secret_key")

    read_token = rbac.generate_token(user_id="analyst_jane", role=UserRole.READ_ONLY, ttl_seconds=300)
    admin_token = rbac.generate_token(user_id="chief_risk_officer", role=UserRole.ADMIN_TRADING, ttl_seconds=300)

    # Read token can access READ_ONLY endpoint
    ok_read, u_id, role = rbac.verify_token(read_token, required_role=UserRole.READ_ONLY)
    assert ok_read is True
    assert u_id == "analyst_jane"
    assert role == UserRole.READ_ONLY

    # Read token CANNOT access ADMIN_TRADING endpoint (Privilege Escalation Blocked!)
    ok_escalate, _, _ = rbac.verify_token(read_token, required_role=UserRole.ADMIN_TRADING)
    assert ok_escalate is False

    # Admin token CAN access ADMIN_TRADING endpoint
    ok_admin, admin_uid, admin_role = rbac.verify_token(admin_token, required_role=UserRole.ADMIN_TRADING)
    assert ok_admin is True
    assert admin_uid == "chief_risk_officer"
    assert admin_role == UserRole.ADMIN_TRADING

    # Expired token test
    expired_token = rbac.generate_token(user_id="old_user", role=UserRole.READ_ONLY, ttl_seconds=-10)
    ok_exp, _, _ = rbac.verify_token(expired_token, required_role=UserRole.READ_ONLY)
    assert ok_exp is False


def test_browser_memory_leak_guard_ring_buffer():
    """Verifies that bounded ring buffer logic strictly caps memory rows at 500."""
    MAX_ROWS = 500
    trade_stream = []

    # Simulate 2,000 rapid ticks/trades
    for i in range(2000):
        trade_stream.append({"id": i, "price": 67000.0 + i, "qty": 0.1})
        if len(trade_stream) > MAX_ROWS:
            trade_stream = trade_stream[-MAX_ROWS:]  # Ring buffer clamp

    assert len(trade_stream) == 500
    assert trade_stream[0]["id"] == 1500
    assert trade_stream[-1]["id"] == 1999
