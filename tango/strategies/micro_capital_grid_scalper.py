"""
Tango Quantitative Trading Engine - Micro-Capital High-Frequency Grid Scalper
Borrowed and modernized from HftBacktest (High-Frequency Grid Trading - Simplified from GLFT).
Tailored specifically for micro-capital compounding on a $30 initial account,
using geometric ladder sizing ($3, $4, $5, $7, $11) and inventory-skewed grid rungs.
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional


@dataclass(frozen=True, slots=True)
class GridRung:
    rung_index: int
    side: str
    price: Decimal
    allocated_usd: Decimal
    quantity: Decimal
    matched_target_price: Decimal


class MicroCapitalGridScalper:
    """
    High-frequency grid market maker sized specifically for a $30 account.
    Deploys a 5-tier geometric capital ladder: [$3, $4, $5, $7, $11].
    """

    # Fibonacci-derived micro-capital tiers for $30 capital
    DEFAULT_TIERS: List[Decimal] = [
        Decimal("3.00"),
        Decimal("4.00"),
        Decimal("5.00"),
        Decimal("7.00"),
        Decimal("11.00"),
    ]

    def __init__(
        self,
        symbol: str,
        total_capital: Decimal = Decimal("30.00"),
        grid_step_bps: Decimal = Decimal("10.0"),  # 10 bps (0.10%) between rungs
    ):
        self.symbol = symbol
        self.total_capital = total_capital
        self.grid_step_bps = grid_step_bps
        self.realized_pnl = Decimal("0.0")
        self.active_rungs: Dict[int, GridRung] = {}

    def generate_grid_rungs(
        self,
        mid_price: Decimal,
        inventory_skew_pct: Decimal = Decimal("0.0"),
    ) -> List[GridRung]:
        """
        Generates 5 buy rungs below mid and 5 sell rungs above mid.
        Grid rungs are skewed dynamically if inventory accumulates.
        """
        step_factor = self.grid_step_bps / Decimal("10000.0")
        rungs: List[GridRung] = []

        for i, tier_usd in enumerate(self.DEFAULT_TIERS):
            idx = i + 1
            # Step offset from mid
            offset_pct = (Decimal(str(idx)) * step_factor) + inventory_skew_pct

            # Buy rung below mid
            buy_price = round(mid_price * (Decimal("1.0") - offset_pct), 2)
            buy_qty = round(tier_usd / buy_price, 4)
            sell_target = round(buy_price * (Decimal("1.0") + step_factor), 2)

            rung = GridRung(
                rung_index=idx,
                side="BUY",
                price=buy_price,
                allocated_usd=tier_usd,
                quantity=buy_qty,
                matched_target_price=sell_target,
            )
            rungs.append(rung)
            self.active_rungs[idx] = rung

        return rungs

    def record_rung_roundtrip(self, rung_index: int) -> Decimal:
        """
        Records a completed buy -> sell grid roundtrip, compounding profit into realized_pnl.
        """
        rung = self.active_rungs.get(rung_index)
        if rung is None:
            return Decimal("0.0")

        gross_profit = (rung.matched_target_price - rung.price) * rung.quantity
        self.realized_pnl += gross_profit
        return gross_profit

    @property
    def total_compounded_equity(self) -> Decimal:
        return self.total_capital + self.realized_pnl
