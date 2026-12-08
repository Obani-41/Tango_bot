"""
Action Policy & Position Type Manager (Adapted from WonderTrader ActionPolicyMgr)
================================================================================
Enforces explicit action classification and strict position type rules:
- OPEN_LONG: Initiating or adding to long exposure.
- CLOSE_LONG: Liquidating existing long inventory.
- OPEN_SHORT: Initiating or adding to short exposure.
- CLOSE_SHORT: Liquidating existing short inventory.

Guarantees:
1. Prevents accidental net position inversion.
2. Enforces per-symbol maximum long, short, and per-order lot limits.
3. Separates risk reduction (closing) from risk addition (opening).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Optional, Tuple


@dataclass
class SymbolLimits:
    max_long_qty: Decimal
    max_short_qty: Decimal
    max_order_qty: Decimal


class ActionPolicyManager:
    def __init__(self):
        self._symbol_limits: Dict[str, SymbolLimits] = {}

    def set_symbol_limits(
        self,
        symbol: str,
        max_long_qty: Decimal,
        max_short_qty: Decimal,
        max_order_qty: Decimal,
    ) -> None:
        """Sets position and order quantity boundaries for a symbol."""
        self._symbol_limits[symbol] = SymbolLimits(
            max_long_qty=max_long_qty,
            max_short_qty=max_short_qty,
            max_order_qty=max_order_qty,
        )

    def classify_and_validate(
        self,
        symbol: str,
        side: str,  # "BUY" or "SELL"
        quantity: Decimal,
        current_long_qty: Decimal = Decimal("0.0"),
        current_short_qty: Decimal = Decimal("0.0"),
    ) -> Tuple[bool, str, str]:
        """
        Classifies the intent into OPEN/CLOSE actions and validates against risk policy.
        Returns:
            (is_valid: bool, action_type: str, reason: str)
        """
        s = side.upper()
        if s not in ("BUY", "SELL"):
            return False, "UNKNOWN", f"Invalid side: {side}"

        if quantity <= Decimal("0.0"):
            return False, "UNKNOWN", "Quantity must be strictly positive"

        if s == "BUY":
            action_type = "CLOSE_SHORT" if current_short_qty > Decimal("0.0") else "OPEN_LONG"
        else:
            action_type = "CLOSE_LONG" if current_long_qty > Decimal("0.0") else "OPEN_SHORT"

        limits = self._symbol_limits.get(symbol)
        if limits and quantity > limits.max_order_qty:
            return False, action_type, f"Order qty {quantity} exceeds max_order_qty {limits.max_order_qty}"

        if action_type == "CLOSE_SHORT":
            if quantity > current_short_qty:
                return False, "CLOSE_SHORT", f"Close short qty {quantity} exceeds open short {current_short_qty}"
            return True, "CLOSE_SHORT", "PASSED"
        elif action_type == "OPEN_LONG":
            new_long = current_long_qty + quantity
            if limits and new_long > limits.max_long_qty:
                return False, "OPEN_LONG", f"Total long {new_long} exceeds max_long_qty {limits.max_long_qty}"
            return True, "OPEN_LONG", "PASSED"
        elif action_type == "CLOSE_LONG":
            if quantity > current_long_qty:
                return False, "CLOSE_LONG", f"Close long qty {quantity} exceeds open long {current_long_qty}"
            return True, "CLOSE_LONG", "PASSED"
        elif action_type == "OPEN_SHORT":
            new_short = current_short_qty + quantity
            if limits and new_short > limits.max_short_qty:
                return False, "OPEN_SHORT", f"Total short {new_short} exceeds max_short_qty {limits.max_short_qty}"
            return True, "OPEN_SHORT", "PASSED"

        return False, "UNKNOWN", "Unhandled action state"
