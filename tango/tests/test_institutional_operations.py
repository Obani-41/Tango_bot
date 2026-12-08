"""
Tango Institutional Operations & Forensics Test Suite.
Verifies:
1. Out-of-Band Control Plane & CPU core affinity isolation (Cores 0-1 Mgmt vs Cores 2-3 Trading).
2. Cryptographic Config Hashing & Build Provenance (Git commit SHA, C++ flags, SHA-256 config hash).
3. Real-Time State Machine & Circuit-Breaker Matrix (7 independent risk guards with timestamps).
4. Automated Alerting Escalation Daemon (PagerDuty, Telegram, Webhook with forensic snapshots).
"""

import os
import json
import pytest
from tango.api.dashboard_forensics import (
    BuildProvenanceRegistry,
    CircuitBreakerMatrix,
    OutOfBandControlPlane,
    OutOfBandAlertingDaemon,
)


def test_build_provenance_and_cryptographic_config_hashing():
    """Verifies that Git SHA, compiler flags, and SHA-256 config hash are computed deterministically."""
    sample_config = {
        "max_drawdown_limit_pct": 4.0,
        "daily_drawdown_limit_pct": 2.5,
        "max_order_to_trade_ratio": 25.0,
        "dead_man_timeout_sec": 10.0,
    }
    registry = BuildProvenanceRegistry(config_dict=sample_config)
    prov = registry.get_provenance()

    # Commit SHA
    assert "git_commit_sha" in prov
    assert len(prov["git_commit_sha"]) >= 8
    assert prov["git_commit_short"] == prov["git_commit_sha"][:8]

    # C++ compiler flags
    assert "g++" in prov["cpp_compiler"]
    assert "-O3" in prov["cpp_compiler_flags"]
    assert "-std=c++20" in prov["cpp_compiler_flags"]
    assert "-march=native" in prov["cpp_compiler_flags"]

    # SHA-256 hash of active risk config
    assert "risk_config_sha256" in prov
    assert len(prov["risk_config_sha256"]) == 64

    # Trade log provenance header
    header = registry.get_trade_provenance_header()
    assert "[PROV:" in header
    assert prov["git_commit_short"] in header
    assert prov["risk_config_short"] in header

    # Verify that updating config deterministically changes the hash
    updated_config = dict(sample_config)
    updated_config["max_drawdown_limit_pct"] = 3.5
    new_hash = registry.update_config(updated_config)
    assert new_hash != prov["risk_config_sha256"]
    assert len(new_hash) == 64


def test_circuit_breaker_matrix_state_machine():
    """Verifies 7 independent risk guards, nominal states, trip transitions, and timestamps."""
    matrix = CircuitBreakerMatrix()
    state = matrix.get_matrix()

    assert state["overall_state"] == "GREEN"
    assert state["total_guards"] == 7
    assert state["healthy_guards"] == 7
    assert state["tripped_guards"] == 0

    guard_ids = [g["guard_id"] for g in state["matrix"]]
    expected_guards = [
        "feed_health",
        "clock_sync",
        "otr_ratio",
        "daily_drawdown",
        "burn_rate",
        "margin_ratio",
        "dead_man_switch",
    ]
    for eg in expected_guards:
        assert eg in guard_ids

    # Simulate OTR spike into Warning (AMBER)
    matrix.update_guard("otr_ratio", status="AMBER", current_value="20.5:1", details="Approaching 25:1 limit")
    state_amber = matrix.get_matrix()
    assert state_amber["overall_state"] == "AMBER"
    assert state_amber["warning_guards"] == 1

    # Simulate Hard Daily Drawdown Breach (RED)
    matrix.trip_guard("daily_drawdown", reason="Daily drawdown reached -4.15% >= -4.00% limit")
    state_red = matrix.get_matrix()
    assert state_red["overall_state"] == "RED"
    assert state_red["tripped_guards"] == 1

    dd_guard = [g for g in state_red["matrix"] if g["guard_id"] == "daily_drawdown"][0]
    assert dd_guard["status"] == "RED"
    assert dd_guard["last_tripped_timestamp"] is not None
    assert "TRIPPED" in dd_guard["details"]


def test_out_of_band_control_plane_isolation():
    """Verifies CPU core pinning separation and management socket telemetry."""
    cp = OutOfBandControlPlane()
    status = cp.get_status()

    assert status["control_plane_type"] == "ISOLATED_UNIX_SOCKET_IPC"
    assert status["management_socket_path"] == "/tmp/tango_mgmt.sock"
    assert status["management_cpu_cores"] == [0, 1]
    assert status["trading_hotpath_cores"] == [2, 3]
    assert status["cpu_affinity_isolated"] is True
    assert "SCHED_FIFO" in status["ddos_resilience"]


def test_out_of_band_alerting_daemon_escalation(tmp_path):
    """Verifies emergency snapshot generation and multi-channel alert dispatch."""
    daemon = OutOfBandAlertingDaemon(
        pagerduty_key="test_pd_key",
        telegram_token="test_bot_token",
        telegram_chat_id="test_chat_id",
        webhook_url="https://httpbin.org/post",
    )
    # Redirect snapshot path to temporary location
    test_snapshot_file = str(tmp_path / "emergency_snapshot.json")
    daemon.SNAPSHOT_PATH = test_snapshot_file

    diag_context = {
        "symbol": "BTC/USDT",
        "internal_qty": 0.45,
        "exchange_qty": 0.50,
        "drift_btc": 0.05,
    }

    res = daemon.trigger_emergency_alert(
        invariant_name="POSITION_DRIFT",
        reason="Internal inventory deviated by > 0.05 BTC from exchange balance",
        diagnostic_context=diag_context,
    )

    assert res["alert_dispatched"] is True
    assert res["incident_id"].startswith("INC-")
    assert res["channels"]["pagerduty"] is True
    assert res["channels"]["telegram"] is True
    assert res["channels"]["webhook"] is True

    # Verify diagnostic snapshot was written to disk
    assert os.path.exists(test_snapshot_file)
    with open(test_snapshot_file, "r") as f:
        data = json.load(f)
    assert data["invariant_tripped"] == "POSITION_DRIFT"
    assert data["extra_data"]["drift_btc"] == 0.05
