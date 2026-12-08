"""
Ultra-Low Latency In-Memory Async Event Bus (Tier-1 Hot Path).
Supports filtered subscriptions, sub-millisecond dispatch, and error isolation.
"""

from __future__ import annotations
import asyncio
import logging
import time
from typing import Callable, Coroutine, Dict, List, Type, Any
from tango.core.events import Event

logger = logging.getLogger("tango.bus")


class EventBus:
    def __init__(self, maxsize: int = 50000):
        self._queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=maxsize)
        self._subscribers: Dict[Type[Event], List[Callable[[Any], Coroutine[Any, Any, None]]]] = {}
        self._running: bool = False
        self._dispatch_task: asyncio.Task | None = None
        self._total_dispatched: int = 0
        self._total_errors: int = 0
        self._last_dispatch_latency_ms: float = 0.0

    def subscribe(self, event_type: Type[Event], handler: Callable[[Any], Coroutine[Any, Any, None]]) -> None:
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        if handler not in self._subscribers[event_type]:
            self._subscribers[event_type].append(handler)

    def unsubscribe(self, event_type: Type[Event], handler: Callable[[Any], Coroutine[Any, Any, None]]) -> None:
        if event_type in self._subscribers and handler in self._subscribers[event_type]:
            self._subscribers[event_type].remove(handler)

    async def publish(self, event: Event) -> bool:
        """Publishes an event to the Tier-1 queue. Drops with error log if queue is full to prevent OOM."""
        try:
            self._queue.put_nowait(event)
            return True
        except asyncio.QueueFull:
            logger.error(f"[BUS CRITICAL] Queue full! Dropping event {event.__class__.__name__}")
            self._total_errors += 1
            return False

    async def start(self) -> None:
        if self._running:
            return
        from tango.core.async_lifecycle import create_managed_task
        self._running = True
        self._dispatch_task = create_managed_task(self._worker(), name="bus_worker")
        logger.info("[BUS] EventBus started successfully.")

    async def stop(self) -> None:
        self._running = False
        if self._dispatch_task:
            from tango.core.async_lifecycle import cancel_and_reap_task
            await cancel_and_reap_task(self._dispatch_task)
            self._dispatch_task = None
        logger.info("[BUS] EventBus stopped.")

    async def _worker(self) -> None:
        while self._running:
            try:
                event = await self._queue.get()
                t0 = time.perf_counter()
                handlers = self._subscribers.get(type(event), [])

                if handlers:
                    # Execute handlers concurrently, isolated from crashes
                    tasks = [asyncio.create_task(self._safe_call(h, event)) for h in handlers]
                    await asyncio.gather(*tasks, return_exceptions=True)

                self._total_dispatched += 1
                self._last_dispatch_latency_ms = (time.perf_counter() - t0) * 1000.0
                self._queue.task_done()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[BUS] Worker exception: {e}", exc_info=True)
                self._total_errors += 1

    async def _safe_call(self, handler: Callable[[Any], Coroutine[Any, Any, None]], event: Event) -> None:
        try:
            await handler(event)
        except Exception as e:
            logger.error(f"[BUS HANDLER ERROR] in {handler.__name__} for {event.__class__.__name__}: {e}", exc_info=True)
            self._total_errors += 1

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    @property
    def metrics(self) -> Dict[str, Any]:
        return {
            "queue_depth": self.queue_depth,
            "total_dispatched": self._total_dispatched,
            "total_errors": self._total_errors,
            "last_latency_ms": round(self._last_dispatch_latency_ms, 3),
            "subscriber_counts": {k.__name__: len(v) for k, v in self._subscribers.items()}
        }
