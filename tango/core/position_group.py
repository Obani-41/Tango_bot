"""
Tango Quantitative Trading Engine - Multi-Leg Position Grouping & Margin Resolver
Borrowed and adapted from QuantConnect LEAN's IPositionGroup & PositionGroupKey.
Unlocks 100% capital efficiency for micro-capital compounding ($30 accounts)
by netting risk across binary prediction markets (Polymarket Yes/No) and delta-neutral crypto pairs.
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True, slots=True)
class PositionLeg:
    """Individual leg within a multi-component trading position."""
    symbol: str
    quantity: Decimal
    entry_price: Decimal
    unit_ratio: Decimal  # e.g., +1.0 for Yes, +1.0 for No; or +1.0 Spot, -1.0 Perp


@dataclass(frozen=True, slots=True)
class PositionGroupKey:
    """
    Deterministic identifier for a position group.
    Constructed from an immutable sorted tuple of (symbol, unit_ratio).
    Guarantees that (-1 BTC_PERP, +1 BTC_SPOT) == (+1 BTC_SPOT, -1 BTC_PERP).
    """
    group_type: str  # "PREDICTION_MARKET_DUTCH_BOOK", "SPOT_PERP_BASIS", "OPTIONS_SPREAD"
    legs_key: Tuple[Tuple[str, Decimal], ...]

    @classmethod
    def create(cls, group_type: str, legs: List[Tuple[str, Decimal]]) -> "PositionGroupKey":
        sorted_legs = tuple(sorted(legs, key=lambda x: x[0]))
        return cls(group_type=group_type, legs_key=sorted_legs)


class PositionGroup:
    """
    Atomic multi-leg position bundle that computes true net portfolio margin
    instead of charging independent margin on each constituent leg.
    """

    def __init__(self, key: PositionGroupKey):
        self.key = key
        self._legs: Dict[str, PositionLeg] = {}

    def add_leg(self, leg: PositionLeg) -> None:
        """Adds or updates a leg inside the position group."""
        self._legs[leg.symbol] = leg

    def get_leg(self, symbol: str) -> Optional[PositionLeg]:
        return self._legs.get(symbol)

    @property
    def leg_count(self) -> int:
        return len(self._legs)

    def calculate_net_initial_margin(self) -> Decimal:
        """
        Calculates net initial margin requirement.
        For Prediction Markets (Yes + No binary tokens):
          - Traditional broker margin: Cost(Yes) + Cost(No) = 2x collateral.
          - Tango PositionGroup margin: Net cash required to acquire the bundle.
            Since Yes + No pays $1.00 at resolution, the maximum downside risk is:
            MaxLoss = max(0, Cost(Yes) + Cost(No) - $1.00 * Lots).
        """
        if self.key.group_type == "PREDICTION_MARKET_DUTCH_BOOK":
            if len(self._legs) < 2:
                # Incomplete group: charge full margin on partial leg
                return sum(leg.quantity * leg.entry_price for leg in self._legs.values())

            # Dutch-book pair: e.g. Yes @ $0.48, No @ $0.49
            legs = list(self._legs.values())
            leg_a, leg_b = legs[0], legs[1]
            min_lots = min(abs(leg_a.quantity), abs(leg_b.quantity))

            bundle_cost_per_lot = leg_a.entry_price + leg_b.entry_price
            payout_per_lot = Decimal("1.00")

            # If bundle cost < payout, trade has locked-in arbitrage profit!
            # Downside risk is zero; required margin is strictly the capital to hold the lock.
            downside_risk = max(Decimal("0.0"), (bundle_cost_per_lot - payout_per_lot) * min_lots)
            return downside_risk

        elif self.key.group_type == "SPOT_PERP_BASIS":
            # Delta-neutral hedge (Spot Long + Perp Short):
            # Maintenance basis buffer: only 5% margin required to absorb funding rate / spread drift.
            legs = list(self._legs.values())
            if len(legs) >= 2:
                gross_notional = sum(leg.quantity * leg.entry_price for leg in legs)
                basis_buffer_rate = Decimal("0.05")  # 5% buffer
                return gross_notional * basis_buffer_rate

        # Default fallback: sum of absolute leg values
        return sum(abs(leg.quantity) * leg.entry_price for leg in self._legs.values())

    def calculate_unrealized_pnl(self, current_prices: Dict[str, Decimal]) -> Decimal:
        """Computes net unrealized PnL across all legs in the group."""
        total_pnl = Decimal("0.0")
        for sym, leg in self._legs.items():
            market_price = current_prices.get(sym, leg.entry_price)
            leg_pnl = (market_price - leg.entry_price) * leg.quantity
            total_pnl += leg_pnl
        return total_pnl
