"""
Unit and Integration Tests for Package 38:
Web UI Dashboard: Enterprise SRE & Incident Command Center
"""

import os
import time
import json
import shutil
import tarfile
import subprocess
import pytest
from starlette.testclient import TestClient
from tango.api.app import app
from tango.pipeline.sre_command_center import (
    AirGappedOutOfBandKillDaemon,
    SloErrorBudgetManager,
    ForensicIncidentBundleExporter,
)


def test_air_gapped_oob_kill_daemon_execution():
    """Verify that the out-of-band kill daemon dispatches exchange REST cancellations
    even if the primary trading engine is completely detached."""
    daemon = AirGappedOutOfBandKillDaemon(is_sandbox=True)
    now_ns = int(time.time_ns())

    res = daemon.execute_kill(
        token=daemon.psk_secret,
        timestamp_ns=now_ns,
        venue="ALL",
        action="DELETE_ALL_ORDERS_CLOSE_POSITIONS",
        operator_reason="MANUAL_OUT_OF_BAND_EMERGENCY_HALT"
    )

    assert res["status"] == "EXECUTED_SUCCESS"
    assert "verification" in res
    assert res["verification"]["is_authorized"] is True
    assert res["verification"]["is_replay_rejected"] is False

    # Verify all exchange REST responses are populated
    exchanges = res["exchange_responses"]
    assert "BINANCE" in exchanges
    assert "BYBIT" in exchanges
    assert "OKX" in exchanges
    assert "COINBASE" in exchanges

    for venue, calls in exchanges.items():
        assert calls["cancel_open_orders"]["status_code"] == 200
        assert "DELETE" in calls["cancel_open_orders"]["endpoint"]
        assert calls["close_positions"]["status_code"] == 200
        assert "POST" in calls["close_positions"]["endpoint"]

    # Verify audit history
    status = daemon.get_status()
    assert status["total_kill_events"] >= 1
    assert status["recent_audit_trail"][-1]["incident_id"] == res["incident_id"]


def test_oob_kill_replay_attack_and_unauthorized_token():
    """Verify replay protection nonce (30s window) and unauthorized token rejection."""
    daemon = AirGappedOutOfBandKillDaemon(is_sandbox=True)
    now_ns = int(time.time_ns())

    # Case A: Replay attack (request timestamp 45s in the past > 30s max skew)
    stale_ts = now_ns - (45 * 1_000_000_000)
    res_stale = daemon.execute_kill(
        token=daemon.psk_secret,
        timestamp_ns=stale_ts,
        venue="BINANCE",
        action="DELETE_ALL",
        operator_reason="STALE_REPLAY_ATTACK"
    )
    assert res_stale["status"] == "REJECTED_UNAUTHORIZED"
    assert res_stale["verification"]["is_replay_rejected"] is True
    assert res_stale["verification"]["is_authorized"] is False

    # Case B: Forged token
    res_forged = daemon.execute_kill(
        token="FORGED_UNAUTHORIZED_TOKEN_000",
        timestamp_ns=now_ns,
        venue="BINANCE",
        action="DELETE_ALL",
        operator_reason="FORGED_TOKEN_ATTACK"
    )
    assert res_forged["status"] == "REJECTED_UNAUTHORIZED"
    assert res_forged["verification"]["is_replay_rejected"] is False
    assert res_forged["verification"]["is_authorized"] is False


def test_google_sre_slo_error_budget_burn_rate():
    """Verify Google SRE Multi-Window Multi-Burn-Rate alerting logic."""
    mgr = SloErrorBudgetManager()

    # 1. Baseline state: healthy
    dash = mgr.get_slo_dashboard()
    assert dash["overall_status"] in ("HEALTHY", "MEDIUM_WARN")
    assert len(dash["sli_cards"]) == 4

    tick_sli = [c for c in dash["sli_cards"] if "tick" in c["sli_name"]][0]
    assert tick_sli["observed_sli_pct"] >= 99.95
    assert tick_sli["remaining_budget_pct"] > 0.0

    # 2. Inject rapid burst of tick latency breaches (simulating noisy neighbor)
    for _ in range(400):
        mgr.record_event("tick_latency_under_100us", is_bad=True)

    dash_stressed = mgr.get_slo_dashboard()
    tick_stressed = [c for c in dash_stressed["sli_cards"] if "tick" in c["sli_name"]][0]

    # With 400 bad events, 1h burn rate should surge and trigger alerting before PnL impact
    assert tick_stressed["burn_rate_1h"] > 1.0
    assert tick_stressed["time_to_exhaustion_hours"] < 720.0
    assert tick_stressed["alert_level"] in ("CRITICAL_PAGE", "HIGH_TICKET", "MEDIUM_WARN")


def test_one_click_forensic_incident_bundle_export(tmp_path):
    """Verify that export_bundle packages binary WAL, chrony clock, perf, and config hash into .tar.zst."""
    exporter = ForensicIncidentBundleExporter(bundle_dir=str(tmp_path / "bundles"))

    bundle = exporter.export_bundle(incident_tag="DRILL_ANOMALY_HALT", window_seconds=300)

    assert os.path.exists(bundle["bundle_path"])
    assert bundle["file_size_bytes"] > 500
    assert len(bundle["bundle_sha256"]) == 64
    assert bundle["wal_frames_count"] == 300
    assert bundle["clock_offset_ns"] == 42.5

    # Verify manifest integrity
    manifest = bundle["manifest"]
    assert manifest["incident_tag"] == "DRILL_ANOMALY_HALT"
    assert "hmac_sha256_signature" in manifest
    assert len(manifest["hmac_sha256_signature"]) == 64

    # Extract and inspect archive
    extract_dir = str(tmp_path / "extracted")
    os.makedirs(extract_dir, exist_ok=True)

    tar_path = bundle["bundle_path"]
    if tar_path.endswith(".zst"):
        # Extract via zstd/tar
        cmd = f"tar --zstd -xf '{tar_path}' -C '{extract_dir}'"
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        assert res.returncode == 0
    else:
        with tarfile.open(tar_path, "r:gz") as tar:
            if hasattr(tarfile, "data_filter"):
                tar.extractall(extract_dir, filter="data")
            else:
                tar.extractall(extract_dir)

    # Check contents inside extracted directory
    inc_dir = os.path.join(extract_dir, bundle["incident_id"])
    assert os.path.exists(os.path.join(inc_dir, "bundle_manifest.json"))
    assert os.path.exists(os.path.join(inc_dir, "wal_frames_5min.bin"))
    assert os.path.exists(os.path.join(inc_dir, "chrony_tracking.json"))
    assert os.path.exists(os.path.join(inc_dir, "system_telemetry.json"))
    assert os.path.exists(os.path.join(inc_dir, "runtime_config.json"))
    assert os.path.exists(os.path.join(inc_dir, "error_logs_ringbuffer.log"))

    # Verify chrony telemetry contents
    with open(os.path.join(inc_dir, "chrony_tracking.json")) as f:
        chrony_data = json.load(f)
        assert chrony_data["reference_id"] == "GPS_PPS_ATOM"
        assert chrony_data["stratum"] == 1


def test_fastapi_sre_endpoints():
    """Verify all FastAPI Section 6 SRE endpoints."""
    client = TestClient(app)

    # 1. GET /api/v1/sre/oob_status
    r1 = client.get("/api/v1/sre/oob_status")
    assert r1.status_code == 200
    data1 = r1.json()
    assert "is_sandbox" in data1
    assert "socket_path" in data1

    # 2. GET /api/v1/sre/slo_budget
    r2 = client.get("/api/v1/sre/slo_budget")
    assert r2.status_code == 200
    data2 = r2.json()
    assert "overall_status" in data2
    assert len(data2["sli_cards"]) == 4

    # 3. POST /api/v1/sre/export_incident_bundle
    r3 = client.post("/api/v1/sre/export_incident_bundle", json={
        "incident_tag": "FASTAPI_INTEGRATION_TEST",
        "window_seconds": 300
    })
    assert r3.status_code == 200
    data3 = r3.json()
    assert "bundle_filename" in data3
    assert "bundle_sha256" in data3
    dl_url = data3["download_url"]

    # 4. GET /api/v1/sre/incident_bundle/download/{filename}
    r4 = client.get(dl_url)
    assert r4.status_code == 200
    assert len(r4.content) > 1000

    # 5. POST /api/v1/sre/oob_kill (Valid)
    r5 = client.post("/api/v1/sre/oob_kill", json={
        "token": "TANGO_SOVEREIGN_OOB_KILL_PSK_SECURE_999",
        "venue": "ALL",
        "action": "DELETE_ALL_ORDERS_CLOSE_POSITIONS",
        "reason": "FASTAPI_INTEGRATION_DRILL"
    })
    assert r5.status_code == 200
    assert r5.json()["status"] == "EXECUTED_SUCCESS"

    # 6. POST /api/v1/sre/oob_kill (Unauthorized)
    r6 = client.post("/api/v1/sre/oob_kill", json={
        "token": "INVALID_KEY",
        "venue": "ALL",
        "action": "DELETE_ALL_ORDERS_CLOSE_POSITIONS"
    })
    assert r6.status_code == 401


def test_native_sre_binary_execution():
    """Verify that the C++23 native SRE test binary executes and passes all assertions."""
    cmd = ["/home/user/tango/cpp/test_oob_sre"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert proc.returncode == 0
    assert "ALL PACKAGE 38 NATIVE TESTS PASSED WITH 100% INTEGRITY!" in proc.stdout
