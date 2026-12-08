"""
Weighted Multi-Pool API Throttler (Adapted from Hummingbot AsyncThrottler)
========================================================================
Hierarchical rate limiter capable of managing multiple overlapping rate limit
pools (e.g., Binance IP weight limits, raw order counters, websocket bandwidth).

Prevents HTTP 429 (Rate Limit Exceeded) and HTTP 418 (IP Ban) penalties
during high-frequency trading bursts.
"""

import asyncio
import collections
from dataclasses import dataclass
import time
from typing import Deque, Dict, List, Optional, Tuple


@dataclass
class RateLimitPool:
    pool_id: str
    capacity: int
    time_window_sec: float
    history: Deque[Tuple[float, int]]  # (timestamp, weight)


class WeightedApiThrottler:
    def __init__(self):
        self._pools: Dict[str, RateLimitPool] = {}
        self._endpoint_weights: Dict[str, Dict[str, int]] = {}
        self._default_pool_id = "default"

        # Initialize standard default pool (100 req / sec)
        self.add_pool(self._default_pool_id, capacity=100, time_window_sec=1.0)

    def add_pool(self, pool_id: str, capacity: int, time_window_sec: float) -> None:
        """Registers a rate limit pool with capacity and sliding time window."""
        self._pools[pool_id] = RateLimitPool(
            pool_id=pool_id,
            capacity=capacity,
            time_window_sec=time_window_sec,
            history=collections.deque(),
        )

    def configure_endpoint(self, endpoint: str, weights: Dict[str, int]) -> None:
        """Maps an endpoint or action to weight consumption across pools."""
        self._endpoint_weights[endpoint] = weights

    def _clean_pool(self, pool: RateLimitPool, current_time: float) -> int:
        """Removes expired entries outside the sliding window, returns current used weight."""
        cutoff = current_time - pool.time_window_sec
        while pool.history and pool.history[0][0] <= cutoff:
            pool.history.popleft()
        return sum(w for _, w in pool.history)

    def can_proceed(
        self,
        endpoint: str,
        custom_weights: Optional[Dict[str, int]] = None,
        timestamp: Optional[float] = None,
    ) -> bool:
        """Non-blocking check whether the request is within capacity across all pools."""
        ts = timestamp if timestamp is not None else time.time()
        weights = custom_weights or self._endpoint_weights.get(endpoint, {self._default_pool_id: 1})

        for pool_id, weight in weights.items():
            pool = self._pools.get(pool_id)
            if not pool:
                continue
            used = self._clean_pool(pool, ts)
            if used + weight > pool.capacity:
                return False

        return True

    def acquire(
        self,
        endpoint: str,
        custom_weights: Optional[Dict[str, int]] = None,
        timestamp: Optional[float] = None,
    ) -> bool:
        """
        Consumes capacity if available across all applicable pools.
        Returns True if acquired, False if capacity was exceeded.
        """
        ts = timestamp if timestamp is not None else time.time()
        weights = custom_weights or self._endpoint_weights.get(endpoint, {self._default_pool_id: 1})

        if not self.can_proceed(endpoint, custom_weights=weights, timestamp=ts):
            return False

        # Record consumption in each pool
        for pool_id, weight in weights.items():
            pool = self._pools.get(pool_id)
            if pool:
                pool.history.append((ts, weight))

        return True

    async def wait_and_acquire(
        self,
        endpoint: str,
        custom_weights: Optional[Dict[str, int]] = None,
        timeout_sec: float = 5.0,
        poll_interval_sec: float = 0.01,
    ) -> bool:
        """
        Asynchronously waits until rate limit capacity becomes available, then consumes it.
        Times out if capacity is not freed within timeout_sec.
        """
        start_time = time.time()
        while time.time() - start_time < timeout_sec:
            if self.acquire(endpoint, custom_weights=custom_weights):
                return True
            await asyncio.sleep(poll_interval_sec)
        return False

    def get_pool_status(self, pool_id: str, timestamp: Optional[float] = None) -> Dict:
        """Returns the current utilization of a rate limit pool."""
        pool = self._pools.get(pool_id)
        if not pool:
            return {"error": f"Pool {pool_id} not found"}

        ts = timestamp if timestamp is not None else time.time()
        used = self._clean_pool(pool, ts)
        return {
            "pool_id": pool.pool_id,
            "capacity": pool.capacity,
            "used": used,
            "remaining": max(0, pool.capacity - used),
            "window_sec": pool.time_window_sec,
            "utilization_pct": round((used / pool.capacity) * 100.0, 1),
        }
