"""
Unit tests for FastAPI + WebSocket Telemetry Server & Mobile Dashboard (dashboard_server.py).
Tests:
1. DashboardPayloadBuilder:
   - Tier progression from base capital ($30.00).
   - High-equity tier completion (100% progress, next_tier=None).
   - Symmetric 2D correlation matrix calculation and diagonal properties.
   - Portfolio heat and dynamic cluster heat calculations.
   - Open position serialization.
2. DashboardConnectionManager:
   - State hydration on connect.
   - Broadcast and dead socket cleanup.
3. Mobile REST Endpoints:
   - GET /api/telemetry/snapshot schema conformity.
   - POST /api/control/halt authentication (401 on invalid token, 200 on valid token).
   - Remote halt/unhalt toggling.
"""

import pytest
import json
from starlette.testclient import TestClient

from tango.risk.compounding_risk_manager import (
    CompoundingLadderRiskManager,
    ExecutionStage,
    OpenPosition,
    build_compounding_ladder,
)
from tango.risk.correlation_engine import DynamicCorrelationEngine
from dashboard_server import (
    DashboardPayloadBuilder,
    DashboardConnectionManager,
    API_SECRET_TOKEN,
    app,
)


def test_payload_builder_base_capital_tier1():
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)
    rm.equity = 30.0
    rm.peak_equity = 30.0
    rm.daily_start_equity = 30.0

    corr = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)
    corr.preload_realistic_history(num_bars=60)
    corr.update_risk_manager_buckets(rm, force=True)

    payload = DashboardPayloadBuilder.build_payload(rm, corr, initial_base_capital=30.0)

    assert payload["type"] == "telemetry_update"
    assert payload["account"]["base_capital"] == 30.0
    assert payload["account"]["equity"] == 30.0
    assert payload["account"]["net_growth_pct"] == 0.0

    # Compounding ladder progress: Tier 1 unlocked ($25), Tier 2 is target ($50)
    ladder = payload["compounding_ladder"]
    assert ladder["current_tier"] == 1
    assert ladder["next_tier"] == 2
    assert ladder["next_target_equity"] == 50.0
    assert "SOLUSDT" in ladder["next_unlock_symbols"]
    assert ladder["dollars_to_next_tier"] == 20.0
    assert ladder["progress_pct"] == pytest.approx(20.0, 0.1)

    # Correlation heatmap 2D symmetric matrix
    heatmap = payload["correlation_heatmap"]
    symbols = heatmap["symbols"]
    matrix = heatmap["matrix"]
    n = len(symbols)
    assert len(matrix) == n
    for i in range(n):
        assert matrix[i][i] == 1.0
        for j in range(i + 1, n):
            assert matrix[i][j] == matrix[j][i]


def test_payload_builder_max_tier_completion():
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE)
    rm.equity = 30000.0
    rm.peak_equity = 30000.0

    corr = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)
    corr.preload_realistic_history(num_bars=60)
    corr.update_risk_manager_buckets(rm, force=True)

    payload = DashboardPayloadBuilder.build_payload(rm, corr, initial_base_capital=30.0)
    ladder = payload["compounding_ladder"]

    assert ladder["current_tier"] == 10
    assert ladder["next_tier"] is None
    assert ladder["dollars_to_next_tier"] == 0.0
    assert ladder["progress_pct"] == 100.0


def test_payload_builder_positions_and_clusters():
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)
    rm.equity = 100.0
    rm.peak_equity = 100.0

    corr = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)
    corr.preload_realistic_history(num_bars=60)
    corr.update_risk_manager_buckets(rm, force=True)

    # Register open position
    pos = OpenPosition(
        symbol="1000PEPEUSDT",
        exchange="binance",
        direction=1,
        qty=1000.0,
        notional_usd=12.50,
        entry_price=0.0125,
        stop_loss=0.0120,
        risk_dollars=0.50,
        correlation_bucket="DYN_CLUSTER_0",
    )
    rm.register_open_position(pos)

    payload = DashboardPayloadBuilder.build_payload(rm, corr, initial_base_capital=30.0)

    assert len(payload["open_positions"]) == 1
    assert payload["open_positions"][0]["symbol"] == "1000PEPEUSDT"
    assert payload["open_positions"][0]["side"] == "LONG"
    assert payload["open_positions"][0]["risk_usd"] == 0.50

    risk_heat = payload["risk_heat"]
    assert risk_heat["total_open_risk_usd"] == 0.50
    cluster_0 = next((c for c in risk_heat["clusters"] if c["bucket_id"] == "DYN_CLUSTER_0"), None)
    if cluster_0:
        assert cluster_0["risk_used_usd"] == 0.50
        assert cluster_0["is_merged_cluster"] is True


@pytest.mark.anyio
async def test_dashboard_connection_manager():
    mgr = DashboardConnectionManager()

    class MockWebSocket:
        def __init__(self, fail=False):
            self.accepted = False
            self.sent_messages = []
            self.fail = fail

        async def accept(self):
            self.accepted = True

        async def send_text(self, text: str):
            if self.fail:
                raise RuntimeError("Connection dropped")
            self.sent_messages.append(text)

    # 1. State hydration on connect
    mgr.latest_snapshot = {"type": "snapshot", "data": 123}
    ws1 = MockWebSocket()
    await mgr.connect(ws1)
    assert ws1.accepted is True
    assert len(ws1.sent_messages) == 1
    assert json.loads(ws1.sent_messages[0])["data"] == 123

    # 2. Broadcasting to active and discarding dead sockets
    ws2 = MockWebSocket()
    await mgr.connect(ws2)
    assert len(mgr.active_connections) == 2

    ws2.fail = True
    await mgr.broadcast({"type": "update", "value": 456})
    assert len(ws1.sent_messages) == 2
    # Dead socket ws2 was discarded
    assert ws2 not in mgr.active_connections
    assert ws1 in mgr.active_connections


def test_rest_endpoints_snapshot_and_halt():
    client = TestClient(app)

    # Test GET /api/telemetry/snapshot
    resp = client.get("/api/telemetry/snapshot")
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "telemetry_update"
    assert "compounding_ladder" in data
    assert "risk_heat" in data
    assert "correlation_heatmap" in data

    # Test POST /api/control/halt without token -> 422/401
    bad_resp = client.post("/api/control/halt", json={"halt": True})
    assert bad_resp.status_code in (401, 422)

    # Test POST /api/control/halt with bad token -> 401
    bad_auth = client.post(
        "/api/control/halt",
        json={"halt": True, "reason": "Test halt"},
        headers={"x-api-token": "wrong_token"},
    )
    assert bad_auth.status_code == 401

    # Test POST /api/control/halt with valid token -> 200
    good_halt = client.post(
        "/api/control/halt",
        json={"halt": True, "reason": "SRE drill emergency halt"},
        headers={"x-api-token": API_SECRET_TOKEN},
    )
    assert good_halt.status_code == 200
    assert good_halt.json()["halted"] is True

    # Check that snapshot reflects halt
    snap = client.get("/api/telemetry/snapshot").json()
    assert snap["status"]["halted"] is True
    assert snap["status"]["halt_reason"] == "SRE drill emergency halt"

    # Unhalt
    unhalt = client.post(
        "/api/control/halt",
        json={"halt": False, "reason": ""},
        headers={"x-api-token": API_SECRET_TOKEN},
    )
    assert unhalt.status_code == 200
    assert unhalt.json()["halted"] is False
