"""
Tango Quantitative Trading Engine - Synthetic Spread Arbitrage Engine
Borrowed and modernized from VNPY (VeighNa) SpreadTrading module.
Constructs real-time synthetic order books between correlated assets and executes
active-leg vs. passive-leg arbitrage with automated unhedged legging risk protection.
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Dict, Optional, Tuple


class LeggingState(str, Enum):
    IDLE = "IDLE"
    PASSIVE_ORDER_POSTED = "PASSIVE_ORDER_POSTED"
    PASSIVE_FILLED_HEDGING_ACTIVE = "PASSIVE_FILLED_HEDGING_ACTIVE"
    HEDGED_COMPLETE = "HEDGED_COMPLETE"
    UNWIND_PROTECTION = "UNWIND_PROTECTION"


@dataclass(frozen=True, slots=True)
class SyntheticSpreadBook:
    """Real-time synthetic order book calculated across Leg A and Leg B."""
    spread_name: str
    symbol_a: str
    symbol_b: str
    bid_price: Decimal  # Bid_A * Mult_A - Ask_B * Mult_B
    ask_price: Decimal  # Ask_A * Mult_A - Bid_B * Mult_B
    bid_volume: Decimal
    ask_volume: Decimal

    @property
    def mid_price(self) -> Decimal:
        return (self.bid_price + self.ask_price) / Decimal("2.0")

    @property
    def spread_width(self) -> Decimal:
        return self.ask_price - self.bid_price


class SyntheticSpreadEngine:
    """
    Manages synthetic order book calculation and 2-phase legging execution.
    - Phase 1 (Passive Leg): Places resting maker limit order on Leg B.
    - Phase 2 (Active Leg): Once Leg B fills, immediately fires market/taker order on Leg A.
    - Safety Unwind: If Leg A fails or times out, immediately unwinds Leg B to avoid naked risk.
    """

    def __init__(
        self,
        spread_name: str,
        symbol_a: str,
        symbol_b: str,
        multiplier_a: Decimal = Decimal("1.0"),
        multiplier_b: Decimal = Decimal("1.0"),
        target_spread_entry: Decimal = Decimal("5.0"),  # Minimum profitable spread
    ):
        self.spread_name = spread_name
        self.symbol_a = symbol_a
        self.symbol_b = symbol_b
        self.multiplier_a = multiplier_a
        self.multiplier_b = multiplier_b
        self.target_spread_entry = target_spread_entry

        self.current_book: Optional[SyntheticSpreadBook] = None
        self.state: LeggingState = LeggingState.IDLE
        self.active_order_id: Optional[str] = None
        self.passive_filled_qty: Decimal = Decimal("0.0")

    def update_quotes(
        self,
        bid_a: Decimal,
        ask_a: Decimal,
        vol_bid_a: Decimal,
        vol_ask_a: Decimal,
        bid_b: Decimal,
        ask_b: Decimal,
        vol_bid_b: Decimal,
        vol_ask_b: Decimal,
    ) -> SyntheticSpreadBook:
        """
        Calculates synthetic order book according to VNPY SpreadTrading equations:
        Spread Bid = Bid_A * Mult_A - Ask_B * Mult_B
        Spread Ask = Ask_A * Mult_A - Bid_B * Mult_B
        """
        spread_bid = (bid_a * self.multiplier_a) - (ask_b * self.multiplier_b)
        spread_ask = (ask_a * self.multiplier_a) - (bid_b * self.multiplier_b)
        spread_bid_vol = min(vol_bid_a, vol_ask_b)
        spread_ask_vol = min(vol_ask_a, vol_bid_b)

        self.current_book = SyntheticSpreadBook(
            spread_name=self.spread_name,
            symbol_a=self.symbol_a,
            symbol_b=self.symbol_b,
            bid_price=spread_bid,
            ask_price=spread_ask,
            bid_volume=spread_bid_vol,
            ask_volume=spread_ask_vol,
        )
        return self.current_book

    def evaluate_entry_signal(self) -> Tuple[bool, Optional[str], Optional[Decimal]]:
        """
        Evaluates whether current synthetic spread justifies posting a passive order.
        Returns (should_enter: bool, target_side: Optional[str], target_price: Optional[Decimal])
        """
        if self.current_book is None or self.state != LeggingState.IDLE:
            return False, None, None

        # Buy Spread when spread ask is cheap (below -target_spread)
        # Sell Spread when spread bid is wide (above +target_spread)
        if self.current_book.bid_price >= self.target_spread_entry:
            # Sell spread: Sell Leg A, Buy Leg B (Passive buy on B first)
            return True, "SELL_SPREAD", self.current_book.bid_price

        elif self.current_book.ask_price <= -self.target_spread_entry:
            # Buy spread: Buy Leg A, Sell Leg B (Passive sell on B first)
            return True, "BUY_SPREAD", self.current_book.ask_price

        return False, None, None

    def on_passive_order_fill(self, filled_qty: Decimal) -> Tuple[str, Decimal]:
        """
        Triggered immediately when Leg B (passive maker) fills.
        Transitions state and returns instructions for immediate active hedging on Leg A.
        """
        self.state = LeggingState.PASSIVE_FILLED_HEDGING_ACTIVE
        self.passive_filled_qty = filled_qty
        # Required hedge quantity on Leg A
        hedge_qty_a = filled_qty * (self.multiplier_a / self.multiplier_b)
        return self.symbol_a, hedge_qty_a

    def on_active_order_fill(self) -> None:
        """Leg A active hedge confirmed filled. Arbitrage locked."""
        self.state = LeggingState.HEDGED_COMPLETE
        self.passive_filled_qty = Decimal("0.0")

    def trigger_safety_unwind(self) -> Tuple[str, str, Decimal]:
        """
        Called if Leg A hedge times out or exchange rejects order.
        Immediately returns instructions to unwind the passive leg to prevent unhedged directional exposure.
        """
        self.state = LeggingState.UNWIND_PROTECTION
        unwind_qty = self.passive_filled_qty
        self.passive_filled_qty = Decimal("0.0")
        return self.symbol_b, "MARKET_UNWIND", unwind_qty
