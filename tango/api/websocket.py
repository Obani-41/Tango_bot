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
        self._seq_id: int = 0

    @property
    def current_seq_id(self) -> int:
        return self._seq_id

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

        self._seq_id += 1
        if isinstance(message, dict) and "seq_id" not in message:
            message["seq_id"] = self._seq_id

        payload = fast_dumps(message)
        
        async with self._lock:
            active = list(self._active_connections)

        if not active:
            return

        async def _send_to_client(ws: WebSocket):
            try:
                if ws.client_state == WebSocketState.CONNECTED:
                    # Non-blocking concurrent write: drops frame if client stalls > 10ms
                    await asyncio.wait_for(ws.send_text(payload), timeout=0.010)
                    return None
                else:
                    return ws
            except asyncio.TimeoutError:
                logger.warning("[WS] Slow client buffer backpressure. Dropped telemetry frame to protect engine.")
                return None
            except Exception:
                return ws

        # Fan out concurrently so slow clients timeout in parallel without serialization stalls
        results = await asyncio.gather(*[_send_to_client(ws) for ws in active], return_exceptions=True)

        dead_sockets = {r for r in results if isinstance(r, WebSocket)}
        if dead_sockets:
            async with self._lock:
                for dead in dead_sockets:
                    self._active_connections.discard(dead)
