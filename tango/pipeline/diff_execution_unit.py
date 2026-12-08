"""
Target-Position Difference Execution Unit (Adapted from WonderTrader WtDiffMinImpactExeUnit)
==========================================================================================
Decouples high-level quantitative strategy signals from low-level execution mechanics.

Strategies declare their target inventory:
    `unit.set_target_position(target_qty)`

The execution unit:
1. Calculates inventory delta: Δ = Target Position - Current Position.
2. Slices large orders into micro-chunks (`max_slice_notional`, `min_slice_notional`).
3. Quotes passively at the best bid/ask to earn maker rebates.
4. Enforces execution timeouts (`order_timeout_sec`), automatically canceling stale orders
   and re-quoting at the updated market depth.
"""

from decimal import Decimal
from typing import Dict, Optional, Tuple
import time


class DiffMinImpactExecutionUnit:
    def __init__(
        self,
        symbol: str,
        max_slice_notional: Decimal = Decimal("10.00"),
        min_slice_notional: Decimal = Decimal("5.00"),
        order_timeout_sec: float = 15.0,
    ):
        self.symbol = symbol
        self.max_slice_notional = max_slice_notional
        self.min_slice_notional = min_slice_notional
        self.order_timeout_sec = order_timeout_sec

        self.target_position: Decimal = Decimal("0.0")
        self.current_position: Decimal = Decimal("0.0")

        self.active_order_id: Optional[str] = None
        self.active_order_side: Optional[str] = None
        self.active_order_price: Decimal = Decimal("0.0")
        self.active_order_qty: Decimal = Decimal("0.0")
        self.active_order_time: float = 0.0

        self._order_seq = 0
        self._total_slices_submitted = 0
        self._total_timeouts = 0

    def set_target_position(self, target_qty: Decimal, timestamp: Optional[float] = None) -> Decimal:
        """Sets the new desired inventory target."""
        self.target_position = target_qty
        diff = self.target_position - self.current_position
        return diff

    def on_tick(
        self,
        bid_price: Decimal,
        ask_price: Decimal,
        current_timestamp: Optional[float] = None,
    ) -> Optional[Dict]:
        """
        Processes market tick. Evaluates active order timeouts or emits new order slice.
        Returns:
            {"action": "CANCEL", "order_id": ...} or
            {"action": "ORDER", "order_id": ..., "side": ..., "price": ..., "quantity": ...}
        """
        ts = current_timestamp if current_timestamp is not None else time.time()

        # 1. Check if active order timed out
        if self.active_order_id is not None:
            if (ts - self.active_order_time) >= self.order_timeout_sec:
                cancel_id = self.active_order_id
                self._total_timeouts += 1
                # Clear active order locally upon cancel emission
                self.active_order_id = None
                return {"action": "CANCEL", "order_id": cancel_id, "reason": "TIMEOUT"}
            return None

        # 2. Check position difference
        diff = self.target_position - self.current_position
        if abs(diff) <= Decimal("0.00000001"):
            return None  # Target reached

        # 3. Determine order parameters
        if diff > Decimal("0.0"):
            side = "BUY"
            price = bid_price  # Passive maker quote at best bid
        else:
            side = "SELL"
            price = ask_price  # Passive maker quote at best ask

        if price <= Decimal("0.0"):
            return None

        # Determine slice size
        remaining_notional = abs(diff) * price
        if remaining_notional < self.min_slice_notional:
            # Below minimum notional: execute remaining if allowed or clamp to minimum notional
            slice_notional = max(remaining_notional, self.min_slice_notional)
        else:
            slice_notional = min(remaining_notional, self.max_slice_notional)

        slice_qty = slice_notional / price
        # Cap slice quantity to remaining diff magnitude
        slice_qty = min(slice_qty, abs(diff))
        slice_qty = Decimal(str(round(slice_qty, 6)))

        if slice_qty <= Decimal("0.0"):
            return None

        self._order_seq += 1
        order_id = f"wt_diff_{self.symbol.replace('/', '_')}_{self._order_seq}"

        self.active_order_id = order_id
        self.active_order_side = side
        self.active_order_price = price
        self.active_order_qty = slice_qty
        self.active_order_time = ts
        self._total_slices_submitted += 1

        return {
            "action": "ORDER",
            "order_id": order_id,
            "symbol": self.symbol,
            "side": side,
            "price": price,
            "quantity": slice_qty,
            "notional": Decimal(str(round(slice_qty * price, 2))),
        }

    def on_order_filled(
        self,
        order_id: str,
        filled_qty: Decimal,
        fill_price: Decimal,
    ) -> Decimal:
        """Records fill and updates current position."""
        if self.active_order_side == "BUY":
            self.current_position += filled_qty
        elif self.active_order_side == "SELL":
            self.current_position -= filled_qty

        if self.active_order_id == order_id:
            self.active_order_id = None

        return self.current_position

    def on_order_cancelled(self, order_id: str) -> None:
        """Handles order cancellation, enabling re-quoting on next tick."""
        if self.active_order_id == order_id:
            self.active_order_id = None

    def get_status(self) -> Dict:
        return {
            "symbol": self.symbol,
            "target_position": self.target_position,
            "current_position": self.current_position,
            "diff": self.target_position - self.current_position,
            "active_order_id": self.active_order_id,
            "total_slices": self._total_slices_submitted,
            "total_timeouts": self._total_timeouts,
        }
