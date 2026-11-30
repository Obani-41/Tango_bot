"""
WebSocket Streaming Hub for Real-Time Telemetry.
Broadcasts sub-second order book updates, position PnL, risk events, and regime alerts to the UI.
"""

from __future__ import annotations
import asyncio
try:
    import orjson
    def fast_dumps(obj: Any) -> str:
        return orjson.dumps(obj, option=orjson.OPT_NON_STR_KEYS).decode("utf-8")
except ImportError:
    import json
    def fast_dumps(obj: Any) -> str:
        return json.dumps(obj)
import logging
from typing import Set, Dict, Any
from starlette.websockets import WebSocket, WebSocketState

logger = logging.getLogger("tango.api.ws")


class WebSocketHub:
    def __init__(self):
        self._active_connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._active_connections.add(websocket)
        logger.info(f"[WS] Client connected. Total active: {len(self._active_connections)}")

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            if websocket in self._active_connections:
                self._active_connections.remove(websocket)
        logger.info(f"[WS] Client disconnected. Total active: {len(self._active_connections)}")

    async def broadcast(self, message: Dict[str, Any]) -> None:
        if not self._active_connections:
            return

        payload = fast_dumps(message)
        dead_sockets = set()

        async with self._lock:
            for ws in list(self._active_connections):
                try:
                    if ws.client_state == WebSocketState.CONNECTED:
                        await ws.send_text(payload)
                    else:
                        dead_sockets.add(ws)
                except Exception:
                    dead_sockets.add(ws)

            for dead in dead_sockets:
                self._active_connections.discard(dead)
