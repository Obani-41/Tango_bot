"""
Tango Quantitative Trading Engine - Microsecond Order Queue Position Simulator
Borrowed and modernized from HftBacktest (ProbQueueModel & RiskAdverseQueueModel).
Eliminates backtest fill optimism by simulating queue priority and Erik Rigtorp's (2013)
power-law probability cancellation distribution in limit order books.
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Optional, Tuple


@dataclass(slots=True)
class RestingOrderQueueState:
    """State of an order resting in the limit order book queue."""
    order_id: str
    symbol: str
    side: str
    price: Decimal
    order_quantity: Decimal
    front_quantity: Decimal   # Volume ahead of this order in the queue
    filled_quantity: Decimal = Decimal("0.0")

    @property
    def is_filled(self) -> bool:
        return self.filled_quantity >= self.order_quantity


class QueuePositionSimulator:
    """
    Simulates realistic limit order queue position dynamics.
    Orders fill only after real market trades have consumed all liquidity ahead in the queue.
    """

    def __init__(self, power_law_exponent: float = 2.0):
        self.power_law_exponent = power_law_exponent
        self._resting_orders: Dict[str, RestingOrderQueueState] = {}

    def on_order_submitted(
        self,
        order_id: str,
        symbol: str,
        side: str,
        price: Decimal,
        quantity: Decimal,
        current_book_depth_at_price: Decimal,
    ) -> RestingOrderQueueState:
        """
        Places a new limit order at the tail of the queue for the specified price level.
        front_quantity equals the current resting depth ahead of this order.
        """
        state = RestingOrderQueueState(
            order_id=order_id,
            symbol=symbol,
            side=side.upper(),
            price=price,
            order_quantity=quantity,
            front_quantity=current_book_depth_at_price,
            filled_quantity=Decimal("0.0"),
        )
        self._resting_orders[order_id] = state
        return state

    def on_market_trade(
        self,
        symbol: str,
        trade_price: Decimal,
        trade_qty: Decimal,
    ) -> List[Tuple[str, Decimal]]:
        """
        Advances queue position when market trades occur at the order's price level.
        Returns list of (order_id, fill_quantity) for orders whose queue position reached 0.
        """
        fills: List[Tuple[str, Decimal]] = []

        for order_id, state in list(self._resting_orders.items()):
            if state.symbol != symbol or state.price != trade_price:
                continue

            if state.front_quantity > Decimal("0.0"):
                consumed_front = min(state.front_quantity, trade_qty)
                state.front_quantity -= consumed_front
                remaining_trade_qty = trade_qty - consumed_front
            else:
                remaining_trade_qty = trade_qty

            # If front queue is exhausted, order begins filling
            if state.front_quantity <= Decimal("0.0") and remaining_trade_qty > Decimal("0.0"):
                needed_fill = state.order_quantity - state.filled_quantity
                fill_qty = min(needed_fill, remaining_trade_qty)
                state.filled_quantity += fill_qty
                fills.append((order_id, fill_qty))

                if state.is_filled:
                    del self._resting_orders[order_id]

        return fills

    def on_depth_decrease(
        self,
        symbol: str,
        price: Decimal,
        prev_depth: Decimal,
        new_depth: Decimal,
    ) -> None:
        """
        Adjusts queue position when book depth decreases using Erik Rigtorp's Power Probability Model:
        P(cancel_behind) = back^n / (back^n + front^n)
        front_qty -= (1 - P(cancel_behind)) * depth_change
        """
        if new_depth >= prev_depth:
            return  # Depth increased: liquidity joins behind us, front_qty unaffected

        depth_change = prev_depth - new_depth

        for state in self._resting_orders.values():
            if state.symbol != symbol or state.price != price:
                continue

            front = float(state.front_quantity)
            back = max(0.0, float(prev_depth) - front)

            if (front + back) <= 0.0:
                continue

            # Rigtorp Power Probability Model
            fn_front = front ** self.power_law_exponent
            fn_back = back ** self.power_law_exponent
            denom = fn_back + fn_front

            p_behind = (fn_back / denom) if denom > 0.0 else 0.5
            p_ahead = 1.0 - p_behind

            # Estimated decrease in front queue
            front_reduction = Decimal(str(round(p_ahead * float(depth_change), 4)))
            state.front_quantity = max(Decimal("0.0"), state.front_quantity - front_reduction)

    def cancel_order(self, order_id: str) -> Optional[RestingOrderQueueState]:
        return self._resting_orders.pop(order_id, None)

    @property
    def active_order_count(self) -> int:
        return len(self._resting_orders)
