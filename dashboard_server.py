"""
FastAPI + WebSocket Telemetry Server & Mobile Dashboard Payload (dashboard_server.py).
Part 2 of 2:
- Mobile-Optimized Matrix Encoding (symbols index array + symmetric 2D float matrix + pre-grouped clusters).
- Compounding Tier Progress Calculator (current tier, next tier, dollar gap, progress 0-100%).
- Connection Manager with Instant State Hydration.
- Remote Emergency Kill-Switch & Stage Control (POST /api/control/halt).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import time
from typing import Any, Dict, List, Optional, Set

from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    from compounding_risk_manager import (
        CompoundingLadderRiskManager,
        ExecutionStage,
        build_compounding_ladder,
    )
    from correlation_engine import DynamicCorrelationEngine
    from execution_router import (
        SimulatedParityExecutionAdapter,
        UnifiedExecutionRouter,
    )
except ImportError:
    from tango.risk.compounding_risk_manager import (
        CompoundingLadderRiskManager,
        ExecutionStage,
        build_compounding_ladder,
    )
    from tango.risk.correlation_engine import DynamicCorrelationEngine
    from tango.pipeline.execution_router import (
        SimulatedParityExecutionAdapter,
        UnifiedExecutionRouter,
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s.%(msecs)03d [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("DashboardTelemetry")

API_SECRET_TOKEN = os.getenv("BOT_API_TOKEN", "change_me_to_strong_env_secret")


# ==============================================================================
# 1. MOBILE-FIRST TELEMETRY PAYLOAD FORMATTER
# ==============================================================================

class DashboardPayloadBuilder:
    """
    Transforms internal RiskManager & CorrelationEngine states into a clean,
    compact JSON schema built for mobile dashboard components.
    """

    @staticmethod
    def build_payload(
        rm: CompoundingLadderRiskManager,
        corr: DynamicCorrelationEngine,
        initial_base_capital: float = 30.0,
    ) -> Dict[str, Any]:
        # 1. Compounding Tier Ladder Progress
        sorted_specs = sorted(rm.specs.values(), key=lambda s: s.tier_order)
        tiers_map: Dict[int, Dict[str, Any]] = {}

        for spec in sorted_specs:
            t = spec.tier_order
            if t not in tiers_map:
                tiers_map[t] = {
                    "tier": t,
                    "asset_class": spec.asset_class,
                    "min_equity": spec.min_equity_required,
                    "unlocked": rm.equity >= spec.min_equity_required,
                    "symbols": [],
                }
            if spec.symbol not in tiers_map[t]["symbols"]:
                tiers_map[t]["symbols"].append(spec.symbol)

        ordered_tiers = list(tiers_map.values())
        unlocked_tiers = [t for t in ordered_tiers if t["unlocked"]]
        locked_tiers = [t for t in ordered_tiers if not t["unlocked"]]

        current_tier = unlocked_tiers[-1] if unlocked_tiers else ordered_tiers[0]
        next_tier = locked_tiers[0] if locked_tiers else None

        if next_tier:
            floor_eq = current_tier["min_equity"] if current_tier["unlocked"] else initial_base_capital
            ceiling_eq = next_tier["min_equity"]
            span = max(0.01, ceiling_eq - floor_eq)
            progress_pct = round(min(100.0, max(0.0, ((rm.equity - floor_eq) / span) * 100.0)), 1)
            dollars_to_next = round(max(0.0, ceiling_eq - rm.equity), 2)
        else:
            progress_pct = 100.0
            dollars_to_next = 0.0

        # 2. Portfolio Heat & Drawdown Gauges
        total_open_risk = sum(p.risk_dollars for p in rm.open_positions.values())
        max_portfolio_usd = rm.equity * rm.max_portfolio_heat
        portfolio_heat_pct = round((total_open_risk / max_portfolio_usd) * 100.0, 1) if max_portfolio_usd > 0 else 0.0

        daily_dd_pct = round(max(0.0, (rm.daily_start_equity - rm.equity) / rm.daily_start_equity) * 100.0, 2)
        peak_dd_pct = round(max(0.0, (rm.peak_equity - rm.equity) / rm.peak_equity) * 100.0, 2)

        # 3. Dynamic Correlation Matrix (2D Array for Fast Mobile Heatmap)
        active_symbols = list(dict.fromkeys(rm.get_unlocked_symbols()))
        n = len(active_symbols)
        matrix: List[List[float]] = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]

        for i in range(n):
            for j in range(i + 1, n):
                s1, s2 = active_symbols[i], active_symbols[j]
                val = corr.latest_matrix.get((s1, s2), corr.latest_matrix.get((s2, s1), 0.0))
                matrix[i][j] = val
                matrix[j][i] = val

        # 4. Group Active DYN_CLUSTER Buckets & Bucket Heat Usage
        clusters: Dict[str, Dict[str, Any]] = {}
        max_bucket_usd = rm.equity * rm.max_bucket_heat

        for sym in active_symbols:
            bucket_name = corr.current_buckets.get(sym, f"ISO_{sym}")
            if bucket_name not in clusters:
                used_risk = sum(
                    p.risk_dollars for p in rm.open_positions.values() if p.correlation_bucket == bucket_name
                )
                clusters[bucket_name] = {
                    "bucket_id": bucket_name,
                    "is_merged_cluster": bucket_name.startswith("DYN_CLUSTER_"),
                    "symbols": [],
                    "risk_used_usd": round(used_risk, 3),
                    "risk_cap_usd": round(max_bucket_usd, 3),
                    "heat_pct": round((used_risk / max_bucket_usd) * 100.0, 1) if max_bucket_usd > 0 else 0.0,
                }
            if sym not in clusters[bucket_name]["symbols"]:
                clusters[bucket_name]["symbols"].append(sym)

        # 5. Active Positions List
        positions_list = [
            {
                "symbol": p.symbol,
                "exchange": p.exchange,
                "side": "LONG" if p.direction == 1 else "SHORT",
                "qty": p.qty,
                "notional_usd": round(p.notional_usd, 2),
                "entry_price": p.entry_price,
                "stop_loss": p.stop_loss,
                "risk_usd": round(p.risk_dollars, 3),
                "bucket": p.correlation_bucket,
            }
            for p in rm.open_positions.values()
        ]

        return {
            "type": "telemetry_update",
            "timestamp_ms": int(time.time() * 1000),
            "status": {
                "stage": rm.stage.value,
                "halted": rm.halted,
                "halt_reason": rm.halt_reason,
                "win_streak": rm.consecutive_wins,
                "loss_streak": rm.consecutive_losses,
            },
            "account": {
                "base_capital": initial_base_capital,
                "equity": round(rm.equity, 2),
                "peak_equity": round(rm.peak_equity, 2),
                "net_growth_pct": round(((rm.equity - initial_base_capital) / initial_base_capital) * 100.0, 2),
                "daily_dd_pct": daily_dd_pct,
                "daily_dd_limit_pct": round(rm.daily_dd_limit * 100.0, 1),
                "peak_dd_pct": peak_dd_pct,
                "peak_dd_limit_pct": round(rm.max_drawdown_halt * 100.0, 1),
            },
            "compounding_ladder": {
                "current_tier": current_tier["tier"],
                "current_asset_class": current_tier["asset_class"],
                "next_tier": next_tier["tier"] if next_tier else None,
                "next_target_equity": next_tier["min_equity"] if next_tier else None,
                "next_unlock_symbols": next_tier["symbols"] if next_tier else [],
                "dollars_to_next_tier": dollars_to_next,
                "progress_pct": progress_pct,
                "tiers": ordered_tiers,
            },
            "risk_heat": {
                "total_open_risk_usd": round(total_open_risk, 3),
                "max_portfolio_risk_usd": round(max_portfolio_usd, 3),
                "portfolio_heat_pct": portfolio_heat_pct,
                "clusters": list(clusters.values()),
            },
            "correlation_heatmap": {
                "window_minutes": corr.window_minutes,
                "threshold": corr.threshold,
                "symbols": active_symbols,
                "matrix": matrix,
            },
            "open_positions": positions_list,
        }


# ==============================================================================
# 2. WEBSOCKET BROADCAST HUB (MULTI-DEVICE MOBILE CLIENT SUPPORT)
# ==============================================================================

class DashboardConnectionManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self.latest_snapshot: Optional[Dict[str, Any]] = None

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)
        # Immediately hydrate new mobile client with latest state
        if self.latest_snapshot:
            try:
                await websocket.send_text(json.dumps(self.latest_snapshot))
            except Exception:
                self.active_connections.discard(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        self.latest_snapshot = payload
        if not self.active_connections:
            return
        message = json.dumps(payload)
        dead_clients = []
        for ws in self.active_connections:
            try:
                await ws.send_text(message)
            except Exception:
                dead_clients.append(ws)
        for ws in dead_clients:
            self.active_connections.discard(ws)


# ==============================================================================
# 3. FASTAPI APPLICATION & LIFECYCLE WIRING
# ==============================================================================

@asynccontextmanager
async def dashboard_lifespan(_app: FastAPI):
    corr_engine.preload_realistic_history(num_bars=60)
    corr_engine.update_risk_manager_buckets(risk_manager, force=True)
    ws_manager.latest_snapshot = DashboardPayloadBuilder.build_payload(risk_manager, corr_engine, 30.0)
    if os.getenv("ENABLE_LIVE_WS", "false").lower() == "true":
        asyncio.create_task(
            router.start_live_streams(
                binance_symbols=["1000PEPEUSDT", "SOLUSDT", "ETHUSDT", "DOGEUSDT", "BTCUSDT"],
                deriv_symbols=["STEP_INDEX", "BOOM_1000", "R_75"],
            )
        )
    yield


app = FastAPI(title="Multi-Exchange Compounding Bot Telemetry", version="1.0.0", lifespan=dashboard_lifespan)

_cors_raw = os.getenv("TANGO_CORS_ORIGINS", "").strip()
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()] if _cors_raw else ["http://127.0.0.1:8000", "http://localhost:8000"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Api-Token"],
)

@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

ws_manager = DashboardConnectionManager()
risk_manager = build_compounding_ladder(stage=ExecutionStage.DEMO)
corr_engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)
exec_adapter = SimulatedParityExecutionAdapter(risk_manager, latency_ms=95)


async def push_dashboard_telemetry(_router_snapshot: Dict[str, Any]) -> None:
    payload = DashboardPayloadBuilder.build_payload(risk_manager, corr_engine, initial_base_capital=30.0)
    await ws_manager.broadcast(payload)


router = UnifiedExecutionRouter(
    risk_manager=risk_manager,
    correlation_engine=corr_engine,
    execution_adapter=exec_adapter,
    telemetry_broadcaster=push_dashboard_telemetry,
)


class HaltRequest(BaseModel):
    halt: bool
    reason: str = "Manual mobile kill-switch"


@app.on_event("startup")
async def startup_event() -> None:
    # Preload realistic price history for instant correlation matrices
    corr_engine.preload_realistic_history(num_bars=60)
    corr_engine.update_risk_manager_buckets(risk_manager, force=True)

    # Seed initial snapshot immediately on server boot
    ws_manager.latest_snapshot = DashboardPayloadBuilder.build_payload(risk_manager, corr_engine, 30.0)

    # Optionally start live streams in background if configured
    if os.getenv("ENABLE_LIVE_WS", "false").lower() == "true":
        asyncio.create_task(
            router.start_live_streams(
                binance_symbols=["1000PEPEUSDT", "SOLUSDT", "ETHUSDT", "DOGEUSDT", "BTCUSDT"],
                deriv_symbols=["STEP_INDEX", "BOOM_1000", "R_75"],
            )
        )


@app.get("/api/telemetry/snapshot")
async def get_snapshot() -> Dict[str, Any]:
    """REST fallback endpoint for initial mobile page load."""
    return DashboardPayloadBuilder.build_payload(risk_manager, corr_engine, initial_base_capital=30.0)


@app.post("/api/control/halt")
async def toggle_bot_halt(req: HaltRequest, x_api_token: str = Header(...)) -> Dict[str, Any]:
    """Authenticated mobile kill-switch to pause/resume trading remotely."""
    if not secrets.compare_digest(x_api_token, API_SECRET_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid API token")
    risk_manager.halted = req.halt
    risk_manager.halt_reason = req.reason if req.halt else ""
    payload = DashboardPayloadBuilder.build_payload(risk_manager, corr_engine, initial_base_capital=30.0)
    await ws_manager.broadcast(payload)
    return {"ok": True, "halted": risk_manager.halted}


@app.websocket("/ws/dashboard")
async def dashboard_ws_endpoint(websocket: WebSocket, token: str = "") -> None:
    if not secrets.compare_digest(token, API_SECRET_TOKEN):
        await websocket.close(code=1008)
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive; supports client ping/pong messages
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
