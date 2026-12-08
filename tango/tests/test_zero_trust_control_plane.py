"""
=============================================================================
TANGO ZERO-TRUST CONTROL PLANE & OPERATOR ERGONOMICS TEST SUITE
=============================================================================
Verifies:
1. Command Idempotency & Monotonic Sequence Tokens (eliminates replay attacks
   and out-of-order network packets).
2. Two-Person / Dual-Confirmation Rule for Risk Limit Increases (blocks
   single-operator parameter overrides).
3. Mandatory Anti-Revenge Cooldown Timers (prevents emotional overrides during drawdowns).
4. Automated Diagnostic Runbooks and Out-of-Band CLI Commands for Dashboard Alerts.
=============================================================================
"""

import time
import pytest
from starlette.testclient import TestClient

from tango.api.app import app
from tango.api.zero_trust_control import (
    CommandIdempotencyManager,
    CommandRejectionReason,
    DualConfirmationRiskGovernor,
    AlertRunbookRegistry,
    OverrideStatus,
)


@pytest.fixture
def test_client():
    return TestClient(app)


class TestCommandIdempotencyAndSequencing:
    """Verifies monotonic sequence counter and cryptographic nonce protections."""

    def test_monotonic_sequence_enforcement(self):
        mgr = CommandIdempotencyManager(max_clock_skew_ms=10000)
        now_ms = int(time.time() * 1000)
        operator = "operator_alice"

        # 1. First valid command (seq = 1)
        ok, reason, _ = mgr.validate_and_record_command(
            operator_id=operator,
            client_seq=1,
            nonce="nonce-uuid-001",
            timestamp_ms=now_ms,
            action_type="FLATTEN_POSITION",
            payload={"symbol": "BTCUSDT"},
        )
        assert ok is True
        assert reason == CommandRejectionReason.NONE
        assert mgr.get_latest_sequence(operator) == 1

        # 2. Duplicate or stale sequence (seq = 1 again) must be rejected
        ok, reason, msg = mgr.validate_and_record_command(
            operator_id=operator,
            client_seq=1,
            nonce="nonce-uuid-002",
            timestamp_ms=now_ms,
            action_type="FLATTEN_POSITION",
            payload={"symbol": "BTCUSDT"},
        )
        assert ok is False
        assert reason == CommandRejectionReason.STALE_SEQUENCE
        assert "Stale sequence" in msg

        # 3. Out-of-order retro sequence (seq = 0) must be rejected
        ok, reason, _ = mgr.validate_and_record_command(
            operator_id=operator,
            client_seq=0,
            nonce="nonce-uuid-003",
            timestamp_ms=now_ms,
            action_type="FLATTEN_POSITION",
            payload={"symbol": "BTCUSDT"},
        )
        assert ok is False
        assert reason == CommandRejectionReason.STALE_SEQUENCE

        # 4. Strictly increasing sequence (seq = 2) succeeds
        ok, reason, _ = mgr.validate_and_record_command(
            operator_id=operator,
            client_seq=2,
            nonce="nonce-uuid-004",
            timestamp_ms=now_ms,
            action_type="FLATTEN_POSITION",
            payload={"symbol": "BTCUSDT"},
        )
        assert ok is True
        assert mgr.get_latest_sequence(operator) == 2

    def test_cryptographic_nonce_replay_rejection(self):
        mgr = CommandIdempotencyManager()
        now_ms = int(time.time() * 1000)
        replayed_nonce = "fixed-cryptographic-token-xyz"

        # Initial submission with nonce
        ok1, reason1, _ = mgr.validate_and_record_command(
            operator_id="op_bob",
            client_seq=1,
            nonce=replayed_nonce,
            timestamp_ms=now_ms,
            action_type="TRIP_KILL_SWITCH",
            payload={},
        )
        assert ok1 is True

        # Replayed packet with same nonce (even with incremented sequence!)
        ok2, reason2, msg2 = mgr.validate_and_record_command(
            operator_id="op_bob",
            client_seq=2,
            nonce=replayed_nonce,
            timestamp_ms=now_ms,
            action_type="TRIP_KILL_SWITCH",
            payload={},
        )
        assert ok2 is False
        assert reason2 == CommandRejectionReason.REPLAYED_NONCE
        assert "Replay attack or duplicate browser packet prevented" in msg2

    def test_timestamp_skew_window(self):
        mgr = CommandIdempotencyManager(max_clock_skew_ms=5000)
        now_ms = int(time.time() * 1000)

        # 10 seconds in the past (> 5000ms max allowed skew)
        stale_ts = now_ms - 10000
        ok, reason, msg = mgr.validate_and_record_command(
            operator_id="op_charlie",
            client_seq=1,
            nonce="nonce-ts-001",
            timestamp_ms=stale_ts,
            action_type="UPDATE_PARAM",
            payload={},
        )
        assert ok is False
        assert reason == CommandRejectionReason.TIMESTAMP_OUT_OF_WINDOW
        assert "Command timestamp skewed" in msg


class TestTwoPersonRuleAndCooldownGovernor:
    """Verifies dual-confirmation rule and anti-revenge trading cooldown timer."""

    def test_self_approval_blocked_by_two_person_rule(self):
        gov = DualConfirmationRiskGovernor(default_cooldown_seconds=0.0)

        # Alice proposes increasing max daily loss from 2.5% to 4.5%
        ok, prop_id, prop = gov.propose_override(
            parameter_name="max_daily_loss_pct",
            proposed_value=4.5,
            proposer_id="operator_alice",
            proposer_role="OPERATOR",
            reason="Drawdown recovery widening",
        )
        assert ok is True
        assert prop.status == OverrideStatus.PENDING_APPROVAL

        # Alice attempts to confirm her own proposal -> Must be strictly blocked!
        approved, msg = gov.confirm_override(
            proposal_id=prop_id,
            approver_id="operator_alice",
            approver_role="ADMIN_TRADING",
        )
        assert approved is False
        assert "TWO-PERSON RULE VIOLATION" in msg

    def test_cooldown_timer_prevents_emotional_override(self):
        # 1.5 seconds cooldown
        gov = DualConfirmationRiskGovernor(default_cooldown_seconds=1.5)

        ok, prop_id, prop = gov.propose_override(
            parameter_name="max_daily_loss_pct",
            proposed_value=5.0,
            proposer_id="operator_alice",
            proposer_role="OPERATOR",
            reason="Revenge trade override",
        )
        assert ok is True

        # Secondary Risk Officer Bob attempts immediate approval before cooldown finishes
        approved, msg = gov.confirm_override(
            proposal_id=prop_id,
            approver_id="risk_officer_bob",
            approver_role="ADMIN_TRADING",
        )
        assert approved is False
        assert "COOLDOWN ACTIVE" in msg
        assert prop.is_cooldown_complete is False

        # Sleep past cooldown period
        time.sleep(1.6)
        assert prop.is_cooldown_complete is True

        # Now Bob can approve
        approved, msg = gov.confirm_override(
            proposal_id=prop_id,
            approver_id="risk_officer_bob",
            approver_role="ADMIN_TRADING",
            hardware_token="YUBIKEY_TOUCH_ACK",
        )
        assert approved is True
        assert "approved and applied" in msg
        assert gov.get_active_parameters()["max_daily_loss_pct"] == 5.0

    def test_insufficient_role_rejection(self):
        gov = DualConfirmationRiskGovernor(default_cooldown_seconds=0.0)

        ok, prop_id, _ = gov.propose_override(
            parameter_name="max_order_size_btc",
            proposed_value=5.0,
            proposer_id="alice",
            proposer_role="OPERATOR",
            reason="Large block quote",
        )
        assert ok is True

        # Approver has READ_ONLY or standard OPERATOR role -> Rejected
        approved, msg = gov.confirm_override(
            proposal_id=prop_id,
            approver_id="bob",
            approver_role="READ_ONLY",
        )
        assert approved is False
        assert "INSUFFICIENT ROLE" in msg


class TestDashboardAlertRunbooks:
    """Verifies that every risk guard links to actionable checklists and live CLI commands."""

    def test_runbook_resolution_and_cli_commands(self):
        registry = AlertRunbookRegistry()

        # OTR warning runbook
        otr_rb = registry.get_runbook("otr_ratio")
        assert otr_rb is not None
        assert "Order-to-Trade Ratio" in otr_rb.name
        assert any("pennying" in step.lower() or "micro-cancellations" in step.lower() for step in otr_rb.checklist)
        assert any("curl" in cmd or "python3" in cmd for cmd in otr_rb.live_cli_commands)

        # Feed Health runbook
        feed_rb = registry.get_runbook("feed_health")
        assert feed_rb is not None
        assert "Market Data Feed" in feed_rb.name
        assert any("arbitration" in step.lower() or "egress" in step.lower() for step in feed_rb.checklist)
        assert any("ping" in cmd or "netstat" in cmd for cmd in feed_rb.live_cli_commands)

        # All runbooks query
        all_rbs = registry.get_all_runbooks()
        assert len(all_rbs) >= 5
        assert "clock_sync" in all_rbs
        assert "daily_drawdown" in all_rbs
        assert "dead_man_switch" in all_rbs


class TestEndToEndControlPlaneAPI:
    """Verifies HTTP endpoints for command execution, runbook retrieval, and dual control."""

    def test_idempotent_command_endpoint_and_409_replay(self, test_client):
        token = "change_me_to_strong_env_secret"
        now_ms = int(time.time() * 1000)

        payload = {
            "operator_id": "operator_e2e",
            "client_seq": 101,
            "nonce": "e2e-nonce-unique-991",
            "timestamp_ms": now_ms,
            "action": "HALT",
            "payload": {"reason": "Test Kill Switch Endpoint"},
        }

        # 1. Valid submission -> 200 OK
        resp1 = test_client.post(
            "/api/v1/control/execute",
            json=payload,
            headers={"X-API-TOKEN": token},
        )
        assert resp1.status_code == 200
        data1 = resp1.json()
        assert data1["action"] == "HALT"
        assert data1["status"] == "SUCCESS"

        # 2. Replay with identical nonce and seq -> 409 Conflict
        resp2 = test_client.post(
            "/api/v1/control/execute",
            json=payload,
            headers={"X-API-TOKEN": token},
        )
        assert resp2.status_code == 409
        err = resp2.json()["detail"]
        assert err["error"] == "COMMAND_REJECTED"

    def test_critical_param_update_intercepted_for_dual_control(self, test_client):
        token = "change_me_to_strong_env_secret"
        now_ms = int(time.time() * 1000)

        # Operator attempts to raise max daily loss to 6.0% via command execute
        payload = {
            "operator_id": "operator_tilt",
            "client_seq": 201,
            "nonce": "nonce-tilt-551",
            "timestamp_ms": now_ms,
            "action": "UPDATE_PARAM",
            "payload": {
                "parameter_name": "max_daily_loss_pct",
                "new_value": 6.0,
                "role": "OPERATOR",
                "reason": "Expanding daily loss during drawdown",
            },
        }

        resp = test_client.post(
            "/api/v1/control/execute",
            json=payload,
            headers={"X-API-TOKEN": token},
        )
        # Must return 202 Accepted (pending dual-confirmation)
        assert resp.status_code == 202
        data = resp.json()
        assert data["status"] == "PENDING_DUAL_CONFIRMATION"
        assert "proposal_id" in data
        assert data["cooldown_seconds"] >= 300.0

    def test_runbook_endpoint_retrieval(self, test_client):
        resp = test_client.get("/api/v1/runbooks/otr_ratio")
        assert resp.status_code == 200
        data = resp.json()
        assert data["guard_id"] == "otr_ratio"
        assert len(data["checklist"]) >= 4
        assert len(data["live_cli_commands"]) >= 2
