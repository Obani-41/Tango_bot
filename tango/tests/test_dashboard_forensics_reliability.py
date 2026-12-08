"""
Package 32 Test Suite: Web UI Dashboard: High-Reliability Operations & Incident Forensics.
Verifies:
1. Deterministic State Replay Scrubbing (tick-by-tick Level-2 Book, C++ Risk Margins, Python Signals, Order States).
2. Automated Anomaly & Drift Alerting Rules (WIRE_LATENCY_DEGRADED, FILL_SLIPPAGE_DRIFT, BOOK_RESYNC_STORM, PYTHON_LOOP_JITTER).
3. Zero-Downtime Blue/Green Binary Swap Protocol (< 500 ms SLA).
4. Full FastAPI endpoints coverage for WAL Replay, SRE Anomaly Alerts, and Blue/Green Cutover.
"""

import subprocess
import time
import pytest
from starlette.testclient import TestClient
from tango.api.app import app
from tango.pipeline.wal_replay_inspector import wal_replay_inspector
from tango.pipeline.anomaly_alert_engine import anomaly_alert_engine, AlertRuleId
from tango.pipeline.blue_green_cutover import blue_green_coordinator


def test_wal_replay_inspector_scrubbing():
    """Verify tick-by-tick deterministic state replay scrubbing through a drawdown incident."""
    sessions = wal_replay_inspector.list_available_sessions()
    assert len(sessions) > 0
    sid = sessions[0]["session_id"]

    # Frame 0: Pre-shock nominal state
    f0 = wal_replay_inspector.get_tick_frame(sid, 0)
    assert f0 is not None
    assert f0["drawdown_phase"] == "PRE_SHOCK"
    assert len(f0["bids"]) == 5
    assert len(f0["asks"]) == 5
    assert f0["cpp_risk_guard"]["safety_floor_breached"] is False
    assert f0["cpp_risk_guard"]["true_trading_drawdown_pct"] == 0.0

    # Frame 20: Adverse market shock
    f20 = wal_replay_inspector.get_tick_frame(sid, 20)
    assert f20 is not None
    assert f20["drawdown_phase"] == "ADVERSE_SHOCK"
    assert f20["mid_price"] < f0["mid_price"]
    assert f20["python_signals"]["z_score"] > 2.0

    # Frame 30: Liquidation buffer breach & emergency scratch
    f30 = wal_replay_inspector.get_tick_frame(sid, 30)
    assert f30 is not None
    assert f30["drawdown_phase"] == "LIQ_BUFFER_TRIP"
    assert f30["cpp_risk_guard"]["safety_floor_breached"] is True
    # Verify emergency scratch order in order states
    scratch_orders = [o for o in f30["order_states"] if "EMERGENCY_SCRATCH" in o["state"]]
    assert len(scratch_orders) > 0
    assert f30["python_signals"]["strategy_action"] == "REDUCE_ONLY_IOC"

    # Frame 45: Recovery & stabilized drawdown
    f45 = wal_replay_inspector.get_tick_frame(sid, 45)
    assert f45 is not None
    assert f45["drawdown_phase"] == "RECOVERED"
    assert f45["cpp_risk_guard"]["true_trading_drawdown_pct"] < 2.5


def test_anomaly_alerting_rules_eval():
    """Verify all 4 automated operational anomaly and drift alerting rules."""
    engine = anomaly_alert_engine

    # Rule 1: WIRE_LATENCY_DEGRADED (> 2x baseline of 8.5ms -> > 17.0ms)
    for _ in range(20):
        engine.record_wire_latency(21.5)
    alerts = engine.evaluate_rules()
    wire_alerts = [a for a in engine.active_alerts.values() if a.rule_id == AlertRuleId.WIRE_LATENCY_DEGRADED]
    assert len(wire_alerts) > 0
    assert wire_alerts[0].current_value > 17.0

    # Rule 2: FILL_SLIPPAGE_DRIFT (> 1.5x modeled of 1.2bps -> > 1.8bps)
    for _ in range(50):
        engine.record_trade_slippage(2.5)
    alerts = engine.evaluate_rules()
    slip_alerts = [a for a in engine.active_alerts.values() if a.rule_id == AlertRuleId.FILL_SLIPPAGE_DRIFT]
    assert len(slip_alerts) > 0
    assert slip_alerts[0].current_value > 1.8

    # Rule 3: BOOK_RESYNC_STORM (> 3 resyncs in 60 seconds)
    now = time.time()
    for offset in [5, 10, 15, 20]:
        engine.record_book_resync(now - offset)
    alerts = engine.evaluate_rules()
    resync_alerts = [a for a in engine.active_alerts.values() if a.rule_id == AlertRuleId.BOOK_RESYNC_STORM]
    assert len(resync_alerts) > 0
    assert resync_alerts[0].current_value > 3.0

    # Rule 4: PYTHON_LOOP_JITTER (> 500 µs)
    for _ in range(20):
        engine.record_python_callback_latency(650.0)
    alerts = engine.evaluate_rules()
    jitter_alerts = [a for a in engine.active_alerts.values() if a.rule_id == AlertRuleId.PYTHON_LOOP_JITTER]
    assert len(jitter_alerts) > 0
    assert jitter_alerts[0].current_value > 500.0


def test_blue_green_cutover_protocol():
    """Verify 5-phase zero-downtime blue/green swap protocol meets < 500 ms SLA."""
    report = blue_green_coordinator.execute_cutover(
        new_version="v2.5.0-verified",
        new_binary_path="/home/user/tango/bin/tango_engine_v250",
    )
    assert report.phase1_preflight_pass is True
    assert report.phase2_shadow_spawn_pass is True
    assert report.phase3_book_sync_pass is True
    assert report.phase4_drift_zero_pass is True
    assert report.total_interruption_ms < 500.0
    assert report.sla_met is True
    assert report.status == "SUCCESS"


def test_blue_green_script_execution():
    """Verify execution of the blue/green binary swap shell script."""
    proc = subprocess.run(
        ["./scripts/blue_green_binary_swap.sh"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert "ZERO-DOWNTIME CUTOVER MET SLA" in proc.stdout


def test_fastapi_endpoints_replay_and_alerts():
    """Verify REST API endpoints for WAL Replay, Anomaly Alerts, and Blue/Green swap."""
    client = TestClient(app)

    # 1. WAL Sessions
    resp = client.get("/api/v1/forensics/wal-replay/sessions")
    assert resp.status_code == 200
    sessions = resp.json()["sessions"]
    assert len(sessions) > 0

    # 2. WAL Tick Frame
    resp = client.get("/api/v1/forensics/wal-replay/frame/15")
    assert resp.status_code == 200
    frame = resp.json()["frame"]
    assert "bids" in frame and "asks" in frame
    assert "cpp_risk_guard" in frame
    assert "python_signals" in frame

    # 3. Alerts Status
    resp = client.get("/api/v1/alerts/status")
    assert resp.status_code == 200
    status = resp.json()
    assert "rules" in status
    assert len(status["rules"]) == 4

    # 4. Simulate Anomaly
    resp = client.post("/api/v1/alerts/simulate", json={"rule_id": "WIRE_LATENCY_DEGRADED", "value": 22.0})
    assert resp.status_code == 200
    data = resp.json()
    assert data["simulated_rule"] == "WIRE_LATENCY_DEGRADED"

    # 5. Blue/Green Cutover API
    resp = client.post("/api/v1/control/blue-green/cutover", json={"new_version": "v2.5.1", "new_binary_path": "/home/user/tango/bin/v251"})
    assert resp.status_code == 200
    cutover = resp.json()["report"]
    assert cutover["sla_met"] is True
    assert cutover["total_interruption_ms"] < 500.0
