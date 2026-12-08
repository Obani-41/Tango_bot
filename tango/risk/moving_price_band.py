"""
Moving Price Band Protection Filter (Adapted from Hummingbot PMM)
================================================================
Dynamic corridor risk filter establishing an adaptive price floor and ceiling
relative to a moving reference price (e.g., rolling mid, VWAP, or anchor price).

Prevents micro-capital market-making strategies from:
1. Buying above the ceiling during euphoric market peaks.
2. Selling below the floor during panic liquidation wicks.
3. Catching "falling knives" when market collapses past the safety floor.
"""

from decimal import Decimal
from typing import Optional, Tuple
import time


class MovingPriceBand:
    def __init__(
        self,
        symbol: str,
        price_floor_pct: Decimal = Decimal("-0.015"),   # -1.5% default floor
        price_ceiling_pct: Decimal = Decimal("0.015"),  # +1.5% default ceiling
        refresh_interval_sec: float = 300.0,            # 5-minute rolling window
        initial_price: Optional[Decimal] = None,
    ):
        self.symbol = symbol
        self.price_floor_pct = price_floor_pct
        self.price_ceiling_pct = price_ceiling_pct
        self.refresh_interval_sec = refresh_interval_sec

        self._reference_price: Decimal = initial_price or Decimal("0.0")
        self._price_floor: Decimal = Decimal("0.0")
        self._price_ceiling: Decimal = Decimal("0.0")
        self._last_refresh_time: float = 0.0
        self._enabled: bool = False

        if initial_price and initial_price > Decimal("0.0"):
            self.update(timestamp=time.time(), price=initial_price, force=True)

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    @property
    def reference_price(self) -> Decimal:
        return self._reference_price

    @property
    def price_floor(self) -> Decimal:
        return self._price_floor

    @property
    def price_ceiling(self) -> Decimal:
        return self._price_ceiling

    @property
    def last_refresh_time(self) -> float:
        return self._last_refresh_time

    def update(
        self,
        timestamp: float,
        price: Decimal,
        force: bool = False,
    ) -> bool:
        """
        Updates the reference price and recalculates the floor and ceiling.
        Only recalculates if `force=True` or the `refresh_interval_sec` has elapsed.
        """
        if price <= Decimal("0.0"):
            return False

        if not self._enabled:
            force = True

        if force or (timestamp - self._last_refresh_time) >= self.refresh_interval_sec:
            self._reference_price = price
            # Floor = Ref * (1 + floor_pct)  [Note: floor_pct is negative, e.g. -0.015 -> 0.985]
            self._price_floor = price * (Decimal("1.0") + self.price_floor_pct)
            # Ceiling = Ref * (1 + ceiling_pct) [e.g. +0.015 -> 1.015]
            self._price_ceiling = price * (Decimal("1.0") + self.price_ceiling_pct)
            self._last_refresh_time = timestamp
            self._enabled = True
            return True

        return False

    def is_price_within_bounds(self, price: Decimal) -> bool:
        """Checks if a price falls within the corridor [floor, ceiling]."""
        if not self._enabled:
            return True
        return self._price_floor <= price <= self._price_ceiling

    def validate_order(
        self,
        side: str,
        order_price: Decimal,
        current_market_price: Optional[Decimal] = None,
    ) -> Tuple[bool, str]:
        """
        Pre-trade risk check against the price band corridor.
        
        Returns:
            (is_allowed: bool, reason: str)
        """
        if not self._enabled:
            return True, "PRICE_BAND_DISABLED"

        s = side.upper()

        if s in ("BUY", "LONG"):
            # 1. Do not place buy orders above the ceiling
            if order_price > self._price_ceiling:
                return False, f"BUY_EXCEEDS_CEILING: {order_price} > {self._price_ceiling}"

            # 2. If market price is crashing below floor, halt buying (falling knife guard)
            if current_market_price and current_market_price < self._price_floor:
                return False, f"MARKET_BELOW_FLOOR_CRASH_GUARD: market={current_market_price} < floor={self._price_floor}"

        elif s in ("SELL", "SHORT"):
            # 1. Do not place sell orders below the floor
            if order_price < self._price_floor:
                return False, f"SELL_BELOW_FLOOR: {order_price} < {self._price_floor}"

            # 2. If market price is runaway above ceiling, halt selling into runaway momentum
            if current_market_price and current_market_price > self._price_ceiling:
                return False, f"MARKET_ABOVE_CEILING_RUNAWAY_GUARD: market={current_market_price} > ceiling={self._price_ceiling}"

        return True, "PASSED"

    def clamp_price(self, side: str, target_price: Decimal) -> Decimal:
        """Clamps an order price within safe band limits."""
        if not self._enabled:
            return target_price

        s = side.upper()
        if s in ("BUY", "LONG"):
            return min(target_price, self._price_ceiling)
        elif s in ("SELL", "SHORT"):
            return max(target_price, self._price_floor)
        return target_price
