"""
Tango Quantitative Trading Engine - Atomic Mass Quoting Engine
Borrowed and modernized from Roq Trading Solutions (roq::MassQuote & roq::CancelQuotes).
Manages multi-level, two-sided order ladders (Bids and Asks) with atomic batch submissions
and cancellations, preventing adverse one-sided execution during rapid spread adjustments.
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, List, Optional


@dataclass(frozen=True, slots=True)
class QuoteLevel:
    """Individual price level in a two-sided market-making ladder."""
    level: int  # 1 for Top of Book (BBO), 2 for second tier, etc.
    side: str   # "BUY" or "SELL"
    price: Decimal
    quantity: Decimal


@dataclass(frozen=True, slots=True)
class MassQuotePackage:
    """Atomic multi-level two-sided quote package."""
    symbol: str
    quote_id: str
    bids: List[QuoteLevel]
    asks: List[QuoteLevel]

    @property
    def total_levels(self) -> int:
        return len(self.bids) + len(self.asks)

    def to_exchange_batch_payload(self) -> List[Dict[str, Any]]:
        """
        Formats into a standard exchange batch order payload
        (compatible with Binance POST /api/v3/batchOrders and Polymarket batch order APIs).
        """
        orders = []
        for q in self.bids:
            orders.append({
                "symbol": self.symbol,
                "side": "BUY",
                "type": "LIMIT",
                "timeInForce": "GTC",
                "price": str(q.price),
                "quantity": str(q.quantity),
                "newClientOrderId": f"{self.quote_id}_B{q.level}",
            })
        for q in self.asks:
            orders.append({
                "symbol": self.symbol,
                "side": "SELL",
                "type": "LIMIT",
                "timeInForce": "GTC",
                "price": str(q.price),
                "quantity": str(q.quantity),
                "newClientOrderId": f"{self.quote_id}_A{q.level}",
            })
        return orders


class MassQuoteManager:
    """
    Orchestrates atomic two-sided market-making quotes.
    Constructs multi-level ladders around a dynamic fair microprice,
    and guarantees atomic cancellations before posting updated ladders.
    """

    def __init__(self, symbol: str, num_levels: int = 3, tick_size: Decimal = Decimal("0.01")):
        self.symbol = symbol
        self.num_levels = num_levels
        self.tick_size = tick_size
        self._current_quote_pkg: Optional[MassQuotePackage] = None
        self._quote_sequence: int = 0

    def generate_ladder(
        self,
        fair_price: Decimal,
        half_spread: Decimal,
        base_lot_size: Decimal,
    ) -> MassQuotePackage:
        """
        Generates an atomic two-sided ladder with num_levels tiers.
        Level 1: fair_price +/- half_spread
        Level 2: fair_price +/- (half_spread + 2 * tick_size)
        Level 3: fair_price +/- (half_spread + 4 * tick_size)
        """
        self._quote_sequence += 1
        quote_id = f"MQ_{self._quote_sequence:06d}"

        bids: List[QuoteLevel] = []
        asks: List[QuoteLevel] = []

        for lvl in range(1, self.num_levels + 1):
            offset = half_spread + (Decimal(str((lvl - 1) * 2)) * self.tick_size)
            bid_price = fair_price - offset
            ask_price = fair_price + offset
            lot_qty = base_lot_size * Decimal(str(lvl))  # Scaling depth

            bids.append(QuoteLevel(level=lvl, side="BUY", price=bid_price, quantity=lot_qty))
            asks.append(QuoteLevel(level=lvl, side="SELL", price=ask_price, quantity=lot_qty))

        self._current_quote_pkg = MassQuotePackage(
            symbol=self.symbol,
            quote_id=quote_id,
            bids=bids,
            asks=asks,
        )
        return self._current_quote_pkg

    def generate_cancel_payload(self) -> Dict[str, Any]:
        """
        Produces an atomic cancellation request for all active resting quotes on this symbol.
        """
        return {
            "symbol": self.symbol,
            "action": "CANCEL_ALL_QUOTES",
            "last_quote_id": self._current_quote_pkg.quote_id if self._current_quote_pkg else None,
        }

    @property
    def current_quote(self) -> Optional[MassQuotePackage]:
        return self._current_quote_pkg
