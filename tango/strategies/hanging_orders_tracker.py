"""
Hanging Orders Tracker (Adapted from Hummingbot Pure Market Making)
===================================================================
Tracks maker limit orders that remain active when one side of a two-sided
market-making pair fills.

Instead of constantly canceling and replacing orders upon single-leg fills,
hanging orders are retained to capture mean-reverting price rebounds, while
enforcing strict risk bounds:
1. Max Age Pruning (max_order_age_sec): Prevents capital stagnation.
2. Adverse Distance Pruning (max_distance_pct): Cancels orders if market price
   drifts too far away, preventing toxic stale liquidity.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Set, Tuple
import time


@dataclass
class HangingOrder:
    order_id: str
    symbol: str
    side: str  # "BUY" or "SELL"
    price: Decimal
    quantity: Decimal
    creation_timestamp: float
    source_pair_id: Optional[str] = None
    age_seconds: float = 0.0


@dataclass
class PairedProposal:
    pair_id: str
    symbol: str
    buy_order_id: str
    sell_order_id: str
    buy_price: Decimal
    sell_price: Decimal
    quantity: Decimal
    timestamp: float
    filled_buy: bool = False
    filled_sell: bool = False


class HangingOrdersTracker:
    def __init__(
        self,
        symbol: str,
        max_order_age_sec: float = 60.0,
        max_distance_pct: Decimal = Decimal("0.015"),  # 1.5% distance threshold
    ):
        self.symbol = symbol
        self.max_order_age_sec = max_order_age_sec
        self.max_distance_pct = max_distance_pct

        # Active paired proposals awaiting initial fill
        self._proposals: Dict[str, PairedProposal] = {}
        # Active hanging orders (single leg remaining after paired leg filled)
        self._hanging_orders: Dict[str, HangingOrder] = {}

        # Telemetry metrics
        self._total_paired_created = 0
        self._total_converted_to_hanging = 0
        self._total_age_expired = 0
        self._total_distance_canceled = 0
        self._total_hanging_filled = 0

    def register_pair(
        self,
        pair_id: str,
        buy_order_id: str,
        sell_order_id: str,
        buy_price: Decimal,
        sell_price: Decimal,
        quantity: Decimal,
        timestamp: Optional[float] = None,
    ) -> PairedProposal:
        """Registers a two-sided maker quote pair."""
        ts = timestamp if timestamp is not None else time.time()
        proposal = PairedProposal(
            pair_id=pair_id,
            symbol=self.symbol,
            buy_order_id=buy_order_id,
            sell_order_id=sell_order_id,
            buy_price=buy_price,
            sell_price=sell_price,
            quantity=quantity,
            timestamp=ts,
        )
        self._proposals[pair_id] = proposal
        self._total_paired_created += 1
        return proposal

    def on_order_filled(
        self,
        order_id: str,
        fill_price: Decimal,
        fill_qty: Decimal,
        timestamp: Optional[float] = None,
    ) -> Optional[HangingOrder]:
        """
        Triggered when an order fills.
        If it's part of an active pair, the unfilled opposing leg converts into a hanging order.
        If it's an existing hanging order, records completion.
        """
        ts = timestamp if timestamp is not None else time.time()

        # Check if it was an active hanging order
        if order_id in self._hanging_orders:
            completed_order = self._hanging_orders.pop(order_id)
            self._total_hanging_filled += 1
            return None

        # Check if it belonged to an active proposal pair
        pair_to_remove = None
        new_hanging_order: Optional[HangingOrder] = None

        for pair_id, pair in self._proposals.items():
            if order_id == pair.buy_order_id:
                # Buy filled -> convert sell into hanging order
                pair.filled_buy = True
                new_hanging_order = HangingOrder(
                    order_id=pair.sell_order_id,
                    symbol=pair.symbol,
                    side="SELL",
                    price=pair.sell_price,
                    quantity=pair.quantity,
                    creation_timestamp=ts,
                    source_pair_id=pair_id,
                )
                self._hanging_orders[pair.sell_order_id] = new_hanging_order
                self._total_converted_to_hanging += 1
                pair_to_remove = pair_id
                break
            elif order_id == pair.sell_order_id:
                # Sell filled -> convert buy into hanging order
                pair.filled_sell = True
                new_hanging_order = HangingOrder(
                    order_id=pair.buy_order_id,
                    symbol=pair.symbol,
                    side="BUY",
                    price=pair.buy_price,
                    quantity=pair.quantity,
                    creation_timestamp=ts,
                    source_pair_id=pair_id,
                )
                self._hanging_orders[pair.buy_order_id] = new_hanging_order
                self._total_converted_to_hanging += 1
                pair_to_remove = pair_id
                break

        if pair_to_remove:
            self._proposals.pop(pair_to_remove, None)

        return new_hanging_order

    def on_order_cancelled(self, order_id: str) -> None:
        """Removes order from tracking if canceled externally."""
        self._hanging_orders.pop(order_id, None)

        # Check pairs
        pairs_to_remove = []
        for pair_id, pair in self._proposals.items():
            if order_id in (pair.buy_order_id, pair.sell_order_id):
                pairs_to_remove.append(pair_id)
        for p_id in pairs_to_remove:
            self._proposals.pop(p_id, None)

    def process_tick(
        self,
        current_mid_price: Decimal,
        current_timestamp: Optional[float] = None,
    ) -> List[Tuple[str, str]]:
        """
        Evaluates hanging orders against age limit and distance to market price.
        Returns a list of (order_id, cancel_reason) for orders that must be canceled.
        """
        ts = current_timestamp if current_timestamp is not None else time.time()
        orders_to_cancel: List[Tuple[str, str]] = []

        for order_id, order in list(self._hanging_orders.items()):
            age = ts - order.creation_timestamp
            order.age_seconds = age

            # 1. Check Age Pruning
            if age >= self.max_order_age_sec:
                orders_to_cancel.append((order_id, "MAX_AGE_EXCEEDED"))
                self._total_age_expired += 1
                self._hanging_orders.pop(order_id, None)
                continue

            # 2. Check Distance to Price Pruning
            # Distance: abs(price - mid) / mid
            if current_mid_price > Decimal("0"):
                distance = abs(order.price - current_mid_price) / current_mid_price
                if distance > self.max_distance_pct:
                    orders_to_cancel.append((order_id, "MAX_DISTANCE_EXCEEDED"))
                    self._total_distance_canceled += 1
                    self._hanging_orders.pop(order_id, None)
                    continue

        return orders_to_cancel

    @property
    def active_hanging_orders(self) -> List[HangingOrder]:
        return list(self._hanging_orders.values())

    @property
    def active_proposals(self) -> List[PairedProposal]:
        return list(self._proposals.values())

    def get_stats(self) -> Dict[str, int]:
        return {
            "paired_created": self._total_paired_created,
            "converted_to_hanging": self._total_converted_to_hanging,
            "hanging_filled": self._total_hanging_filled,
            "age_expired": self._total_age_expired,
            "distance_canceled": self._total_distance_canceled,
            "active_hanging_count": len(self._hanging_orders),
            "active_proposals_count": len(self._proposals),
        }
