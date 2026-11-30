"""
Anti-Red-Flagging & Anti-Exchange-Ban Rate Limiter.
Implements:
1. Token Bucket algorithm with request-weight and order-count capacities.
2. Order-to-Trade Ratio (OTR) limiter to avoid exchange penalties/bans.
3. Micro-jitter generator to eliminate bot behavioral fingerprinting.
4. Auto-backoff on 429/418 HTTP status codes.
"""

from __future__ import annotations
import asyncio
import logging
import random
import time
from typing import Dict, Optional, Tuple

logger = logging.getLogger("tango.rate_limiter")


class ExchangeRateLimiter:
    def __init__(
        self,
        exchange_id: str,
        max_weight_per_min: int = 1200,
        max_orders_per_sec: int = 10,
        max_otr_ratio: float = 20.0,  # Max order cancellations to fills
    ):
        self.exchange_id = exchange_id
        self.max_weight_per_min = max_weight_per_min
        self.max_orders_per_sec = max_orders_per_sec
        self.max_otr_ratio = max_otr_ratio

        # Token Bucket for Request Weight
        self._weight_tokens = float(max_weight_per_min)
        self._last_weight_refill = time.monotonic()
        self._weight_fill_rate = max_weight_per_min / 60.0  # tokens per sec

        # Token Bucket for Orders
        self._order_tokens = float(max_orders_per_sec)
        self._last_order_refill = time.monotonic()
        self._order_fill_rate = float(max_orders_per_sec)

        # OTR Tracking (rolling counters)
        self._total_orders_placed = 0
        self._total_orders_canceled = 0
        self._total_orders_filled = 0
        self._last_otr_reset = time.monotonic()

        # Circuit breaker / Backoff
        self._backoff_until = 0.0
        self._consecutive_rate_limits = 0
        self._lock = asyncio.Lock()

    async def acquire_request_weight(self, weight: int = 1) -> None:
        """Blocks until sufficient weight tokens are available."""
        async with self._lock:
            # Check if under active 429 backoff
            now = time.monotonic()
            if now < self._backoff_until:
                wait_sec = self._backoff_until - now
                logger.warning(f"[{self.exchange_id}] Backoff active. Waiting {wait_sec:.2f}s...")
                await asyncio.sleep(wait_sec)

            # Refill tokens
            now = time.monotonic()
            elapsed = now - self._last_weight_refill
            self._weight_tokens = min(float(self.max_weight_per_min), self._weight_tokens + (elapsed * self._weight_fill_rate))
            self._last_weight_refill = now

            if self._weight_tokens < weight:
                required_wait = (weight - self._weight_tokens) / self._weight_fill_rate
                # Add micro-jitter (5-20ms) to de-synchronize from exchange tick
                jitter = random.uniform(0.005, 0.020)
                total_wait = required_wait + jitter
                logger.info(f"[{self.exchange_id}] Rate limit near threshold. Throttling {total_wait*1000:.1f}ms")
                await asyncio.sleep(total_wait)
                self._weight_tokens = 0.0
            else:
                self._weight_tokens -= weight

    async def acquire_order_slot(self) -> None:
        """Blocks until order rate limit allows a new order, enforcing anti-ban pacing."""
        async with self._lock:
            now = time.monotonic()
            if now < self._backoff_until:
                await asyncio.sleep(self._backoff_until - now)

            elapsed = now - self._last_order_refill
            self._order_tokens = min(float(self.max_orders_per_sec), self._order_tokens + (elapsed * self._order_fill_rate))
            self._last_order_refill = now

            if self._order_tokens < 1.0:
                wait_sec = (1.0 - self._order_tokens) / self._order_fill_rate
                await asyncio.sleep(wait_sec + random.uniform(0.005, 0.015))
                self._order_tokens = 0.0
            else:
                self._order_tokens -= 1.0

            # Record placed order
            self._total_orders_placed += 1

    def record_cancel(self) -> None:
        self._total_orders_canceled += 1

    def record_fill(self) -> None:
        self._total_orders_filled += 1

    @property
    def current_otr(self) -> float:
        """Calculates Order-to-Trade Ratio: (Placed + Canceled) / max(Fills, 1)"""
        denom = max(1, self._total_orders_filled)
        return (self._total_orders_placed + self._total_orders_canceled) / denom

    def is_otr_danger(self) -> bool:
        """True if current OTR is within 85% of exchange ban threshold."""
        return self.current_otr > (self.max_otr_ratio * 0.85)

    def trigger_429_backoff(self, retry_after_sec: Optional[float] = None) -> None:
        """Triggered on HTTP 429 or 418. Implements exponential backoff."""
        self._consecutive_rate_limits += 1
        base_sec = retry_after_sec or (2.0 ** min(self._consecutive_rate_limits, 6))
        # Add random jitter up to 1 second
        backoff = base_sec + random.uniform(0.5, 1.5)
        self._backoff_until = time.monotonic() + backoff
        logger.error(
            f"[{self.exchange_id} CRITICAL] Exchange Rate-Limit 429/418 detected! Backing off for {backoff:.2f}s."
        )

    def reset_backoff(self) -> None:
        self._consecutive_rate_limits = 0
        self._backoff_until = 0.0

    @property
    def metrics(self) -> Dict[str, Any]:
        return {
            "exchange": self.exchange_id,
            "weight_tokens_remaining": round(self._weight_tokens, 1),
            "order_tokens_remaining": round(self._order_tokens, 1),
            "current_otr": round(self.current_otr, 2),
            "otr_danger": self.is_otr_danger(),
            "in_backoff": time.monotonic() < self._backoff_until,
            "consecutive_rate_limits": self._consecutive_rate_limits,
        }
