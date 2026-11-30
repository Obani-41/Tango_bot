"""
FastAPI + WebSocket Telemetry Server & Mobile Dashboard Payload (tango/api/dashboard_server.py).
Re-exports the root compatibility module using a portable repo path.
"""

from __future__ import annotations

from tango.paths import REPO_ROOT
import sys

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dashboard_server import (
    DashboardPayloadBuilder,
    DashboardConnectionManager,
    HaltRequest,
    API_SECRET_TOKEN,
    app,
    ws_manager,
    risk_manager,
    corr_engine,
    exec_adapter,
    router,
    push_dashboard_telemetry,
)

__all__ = [
    "DashboardPayloadBuilder",
    "DashboardConnectionManager",
    "HaltRequest",
    "API_SECRET_TOKEN",
    "app",
    "ws_manager",
    "risk_manager",
    "corr_engine",
    "exec_adapter",
    "router",
    "push_dashboard_telemetry",
]
