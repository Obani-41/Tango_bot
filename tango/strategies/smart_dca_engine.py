"""
Smart Volatility-Adaptive DCA Engine (Adapted from OctoBot DCA & Dip Analyser Modes)
===================================================================================
Staged accumulation engine deploying geometric capital across dynamically spaced
dip levels, computing real-time position VWAP and automated profit exits.

Designed for $30 micro-capital compounding:
- Spreads capital across 3 geometric rungs: $6, $9, $15 (Total = $30.00).
- Dynamically spaces dip tiers based on step percentages or volatility multiples.
- Continuously calculates Volume-Weighted Average Price (VWAP) to lower the break-even
  hurdle as deeper dips are filled.
"""

from decimal import Decimal
from typing import Dict, List, Optional, Tuple


class SmartDcaStepEngine:
    def __init__(
        self,
        symbol: str,
        total_budget: Decimal = Decimal("30.00"),
        rung_allocations: Optional[List[Decimal]] = None,
        take_profit_bps: Decimal = Decimal("20.0"),  # +0.20% above VWAP
    ):
        self.symbol = symbol
        self.total_budget = total_budget
        # Default 3 geometric rungs: $6.00, $9.00, $15.00 = $30.00 (all ≥ $5.00 Binance min notional)
        self.rung_allocations = rung_allocations or [Decimal("6.00"), Decimal("9.00"), Decimal("15.00")]
        self.take_profit_bps = take_profit_bps

        self.reference_price: Decimal = Decimal("0.0")
        self.step_drop_pct: Decimal = Decimal("0.015")  # 1.5% drop per rung
        self._active_rungs: List[Dict] = []
        self._filled_rungs: List[Dict] = []

        self.vwap: Decimal = Decimal("0.0")
        self.total_accumulated_qty: Decimal = Decimal("0.0")
        self.total_invested_notional: Decimal = Decimal("0.0")
        self.take_profit_price: Decimal = Decimal("0.0")

    def initialize_plan(
        self,
        reference_price: Decimal,
        step_drop_pct: Decimal = Decimal("0.015"),
    ) -> List[Dict]:
        """
        Builds the staged DCA order plan starting from reference price.
        Rung 0: Ref * (1 - step_drop_pct * 1)
        Rung 1: Ref * (1 - step_drop_pct * 2)
        Rung 2: Ref * (1 - step_drop_pct * 3)
        """
        if reference_price <= Decimal("0.0"):
            raise ValueError("Reference price must be positive")

        self.reference_price = reference_price
        self.step_drop_pct = step_drop_pct
        self._active_rungs.clear()
        self._filled_rungs.clear()
        self.vwap = Decimal("0.0")
        self.total_accumulated_qty = Decimal("0.0")
        self.total_invested_notional = Decimal("0.0")

        for idx, notional in enumerate(self.rung_allocations):
            mult = Decimal(str(idx + 1))
            rung_price = reference_price * (Decimal("1.0") - (step_drop_pct * mult))
            rung_price_rounded = Decimal(str(round(rung_price, 2)))
            qty = Decimal(str(round(notional / rung_price_rounded, 6)))

            rung = {
                "rung_index": idx,
                "symbol": self.symbol,
                "side": "BUY",
                "target_price": rung_price_rounded,
                "notional": notional,
                "quantity": qty,
                "filled": False,
            }
            self._active_rungs.append(rung)

        return list(self._active_rungs)

    def on_rung_filled(
        self,
        rung_index: int,
        fill_price: Decimal,
        fill_qty: Decimal,
    ) -> Decimal:
        """
        Records a rung fill and recalculates position VWAP and take-profit target.
        Returns the updated VWAP.
        """
        for rung in self._active_rungs:
            if rung["rung_index"] == rung_index and not rung["filled"]:
                rung["filled"] = True
                notional = fill_price * fill_qty
                self._filled_rungs.append({
                    "rung_index": rung_index,
                    "fill_price": fill_price,
                    "fill_qty": fill_qty,
                    "notional": notional,
                })

                self.total_invested_notional += notional
                self.total_accumulated_qty += fill_qty

                # Calculate VWAP
                if self.total_accumulated_qty > Decimal("0.0"):
                    self.vwap = self.total_invested_notional / self.total_accumulated_qty
                    self.vwap = Decimal(str(round(self.vwap, 2)))

                    # TP = VWAP * (1 + take_profit_bps / 10000)
                    tp = self.vwap * (Decimal("1.0") + (self.take_profit_bps / Decimal("10000.0")))
                    self.take_profit_price = Decimal(str(round(tp, 2)))
                break

        return self.vwap

    def check_take_profit(self, current_price: Decimal) -> Tuple[bool, Decimal]:
        """
        Evaluates whether the current price breaches the VWAP take-profit threshold.
        Returns (is_tp_reached, profit_bps).
        """
        if self.total_accumulated_qty <= Decimal("0.0") or self.vwap <= Decimal("0.0"):
            return False, Decimal("0.0")

        if current_price >= self.take_profit_price:
            profit_bps = ((current_price - self.vwap) / self.vwap) * Decimal("10000.0")
            return True, Decimal(str(round(profit_bps, 2)))

        return False, Decimal("0.0")

    def get_status(self) -> Dict:
        return {
            "symbol": self.symbol,
            "reference_price": self.reference_price,
            "vwap": self.vwap,
            "take_profit_price": self.take_profit_price,
            "total_accumulated_qty": self.total_accumulated_qty,
            "total_invested_notional": self.total_invested_notional,
            "rungs_active": len([r for r in self._active_rungs if not r["filled"]]),
            "rungs_filled": len(self._filled_rungs),
        }
