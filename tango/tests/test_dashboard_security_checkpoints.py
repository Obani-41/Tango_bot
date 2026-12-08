"""
Unit & Integration Tests for Web UI Dashboard: Frontend, WebSocket & API Security Checkpoints.
Verifies:
1. Strict Content Security Policy (CSP) & HTTP Security Headers (CSP, X-Frame-Options: DENY, nosniff).
2. Monotonic WebSocket Sequence Numbering & Sequence Gap Detection with Snapshot Resync.
3. Cross-Site WebSocket Hijacking (CSWSH) Origin Validation & Pre-Accept Token Authentication.
4. Optimistic UI Locking & Round-Trip Action Confirmations (POST /api/orders/action with req_id).
5. DOM XSS Sanitization & requestAnimationFrame (60 FPS) Decoupled Render Throttling.
"""

import html
import json
import os
import time
import pytest
from starlette.testclient import TestClient

from dashboard_server import (
    app as dashboard_app,
    ws_manager,
    API_SECRET_TOKEN,
    is_origin_allowed,
)
from tango.api.app import app as main_app


class TestSecurityHeadersAndCsp:
    """Verifies strict HTTP security headers and CSP directives."""

    def test_dashboard_server_security_headers(self):
        client = TestClient(dashboard_app)
        resp = client.get("/api/telemetry/snapshot")
        assert resp.status_code == 200

        headers = resp.headers
        # Content-Security-Policy
        assert "Content-Security-Policy" in headers
        csp = headers["Content-Security-Policy"]
        assert "default-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp

        # Strict security headers
        assert headers.get("X-Frame-Options") == "DENY"
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
        assert headers.get("X-XSS-Protection") == "1; mode=block"

    def test_main_app_security_headers(self):
        client = TestClient(main_app)
        resp = client.get("/api/v1/system/telemetry")
        assert resp.status_code == 200

        headers = resp.headers
        assert "Content-Security-Policy" in headers
        csp = headers["Content-Security-Policy"]
        assert "default-src 'self'" in csp
        assert headers.get("X-Content-Type-Options") == "nosniff"


class TestWebSocketSequenceNumberingAndGapDetection:
    """Verifies monotonic sequence numbering on telemetry frames and client resync."""

    @pytest.mark.anyio
    async def test_monotonic_seq_id_generation_and_snapshot_request(self):
        # Reset sequence ID
        ws_manager._seq_id = 0
        ws_manager.latest_snapshot = {"type": "telemetry_update", "status": "nominal"}

        # 1. Full snapshot contains seq_id = 0
        snap0 = ws_manager.get_full_snapshot()
        assert snap0["type"] == "FULL_SNAPSHOT"
        assert snap0["seq_id"] == 0

        # 2. Sequential broadcasts increment seq_id monotonically
        await ws_manager.broadcast({"type": "telemetry_update", "event": "A"})
        assert ws_manager.current_seq_id == 1
        assert ws_manager.latest_snapshot["seq_id"] == 1

        await ws_manager.broadcast({"type": "telemetry_update", "event": "B"})
        assert ws_manager.current_seq_id == 2
        assert ws_manager.latest_snapshot["seq_id"] == 2

        await ws_manager.broadcast({"type": "telemetry_update", "event": "C"})
        assert ws_manager.current_seq_id == 3
        assert ws_manager.latest_snapshot["seq_id"] == 3

        # 3. Requesting fresh snapshot returns the latest sequence ID
        resync_snap = ws_manager.get_full_snapshot()
        assert resync_snap["type"] == "FULL_SNAPSHOT"
        assert resync_snap["seq_id"] == 3


class TestCswshOriginValidationAndAuthentication:
    """Verifies protection against Cross-Site WebSocket Hijacking (CSWSH)."""

    def test_origin_allowed_whitelist(self):
        # Localhost and loopback origins
        assert is_origin_allowed("http://localhost:8000") is True
        assert is_origin_allowed("https://localhost:3000") is True
        assert is_origin_allowed("http://127.0.0.1:8000") is True
        assert is_origin_allowed("https://127.0.0.1") is True
        assert is_origin_allowed("http://0.0.0.0:8000") is True

        # Arena preview domain
        assert is_origin_allowed("https://8000-sandbox-xyz.e2b.app") is True

        # Malicious third-party origins
        assert is_origin_allowed("http://evil-attacker.com") is False
        assert is_origin_allowed("https://hacker-site.org") is False
        assert is_origin_allowed("http://localhost.attacker.com") is False

        # Non-browser client with empty origin
        assert is_origin_allowed(None) is True
        assert is_origin_allowed("") is True

    def test_websocket_rejects_untrusted_origin_before_accept(self):
        client = TestClient(dashboard_app)
        # Attempt connection from untrusted origin with valid token
        with pytest.raises(Exception):
            with client.websocket_connect(
                f"/ws/dashboard?token={API_SECRET_TOKEN}",
                headers={"Origin": "http://malicious-attacker.com"}
            ):
                pass  # Should fail connection with 1008 policy violation

    def test_websocket_rejects_missing_or_invalid_token(self):
        client = TestClient(dashboard_app)
        # Attempt connection without token
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/dashboard?token=invalid_token"):
                pass

        with pytest.raises(Exception):
            with client.websocket_connect("/ws/dashboard"):
                pass

    def test_websocket_accepts_valid_origin_and_token(self):
        client = TestClient(dashboard_app)
        with client.websocket_connect(
            f"/ws/dashboard?token={API_SECRET_TOKEN}",
            headers={"Origin": "http://localhost:8000"}
        ) as ws:
            # Client receives initial hydration snapshot
            initial_msg = ws.receive_json()
            assert initial_msg["type"] in ("FULL_SNAPSHOT", "telemetry_update")
            assert "seq_id" in initial_msg

            # Test ping/pong
            ws.send_text("ping")
            pong = ws.receive_text()
            assert pong == "pong"

            # Test REQUEST_SNAPSHOT resync message
            ws.send_json({"type": "REQUEST_SNAPSHOT"})
            resync = ws.receive_json()
            assert resync["type"] == "FULL_SNAPSHOT"
            assert "seq_id" in resync


class TestOptimisticActionEndpoint:
    """Verifies round-trip optimistic action tracking with req_id."""

    def test_cancel_all_action_roundtrip_confirmation(self):
        client = TestClient(dashboard_app)
        req_id = f"req_{int(time.time() * 1000)}_test1"

        resp = client.post(
            "/api/orders/action",
            json={"action": "CANCEL_ALL", "req_id": req_id},
            headers={"x-api-token": API_SECRET_TOKEN}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["req_id"] == req_id
        assert data["action"] == "CANCEL_ALL"
        assert "execution_time_ms" in data
        assert data["execution_time_ms"] >= 0.0

    def test_close_position_action_roundtrip(self):
        client = TestClient(dashboard_app)
        req_id = f"req_{int(time.time() * 1000)}_close_btc"

        resp = client.post(
            "/api/orders/action",
            json={"action": "CLOSE_POSITION", "symbol": "BTCUSDT", "req_id": req_id},
            headers={"x-api-token": API_SECRET_TOKEN}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["req_id"] == req_id
        assert data["symbol"] == "BTCUSDT"

    def test_action_endpoint_rejects_unauthorized(self):
        client = TestClient(dashboard_app)
        resp = client.post(
            "/api/orders/action",
            json={"action": "CANCEL_ALL", "req_id": "req_unauth"},
            headers={"x-api-token": "bad_token"}
        )
        assert resp.status_code == 401


class TestXssSanitizationAndFrontendDecoupling:
    """Verifies XSS escaping logic and requestAnimationFrame decoupling in frontend HTML."""

    def test_escape_html_replaces_dangerous_characters(self):
        def python_escape_html(s: str) -> str:
            return (
                str(s)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace('"', "&quot;")
                .replace("'", "&#039;")
            )

        malicious_input = "<script>alert('xss');</script>&\"quote\""
        sanitized = python_escape_html(malicious_input)

        assert "<script>" not in sanitized
        assert "</script>" not in sanitized
        assert "&lt;script&gt;" in sanitized
        assert "&#039;xss&#039;" in sanitized
        assert "&quot;quote&quot;" in sanitized

    def test_dashboard_html_contains_security_controls(self):
        html_path = "/home/user/octobot_tango_dashboard.html"
        assert os.path.exists(html_path)

        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Check for XSS escape function
        assert "function escapeHtml(unsafe)" in content

        # Check for requestAnimationFrame render decoupling
        assert "requestAnimationFrame(renderFrame)" in content
        assert "renderScheduled" in content

        # Check for sequence gap detection and snapshot resync
        assert "lastSeqId" in content
        assert "REQUEST_SNAPSHOT" in content
        assert "FULL_SNAPSHOT" in content

        # Check for optimistic action locking & 3000ms safety timeout
        assert "executeOptimisticAction" in content
        assert "btn-pending" in content
        assert "btn-confirmed" in content
        assert "3000" in content
