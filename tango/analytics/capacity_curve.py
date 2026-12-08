"""
Tango Analytics: Capacity & Market-Impact Ceiling Curve Engine.
Empirically models how net realized edge (in bps per trade) degrades as order size scales (1x, 2x, 5x, 10x).
Calculates the mathematical hard ceiling on strategy capital where self-impact erodes alpha to zero or hurdle.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Any, Tuple

from tango.core.fast_core import calc_market_impact_bps, solve_capacity_ceiling_qty


@dataclass
class SizingScalePoint:
    multiplier: float       # 1.0, 2.0, 5.0, 10.0
    order_qty: float
    gross_alpha_bps: float
    impact_bps: float
    fee_bps: float
    net_edge_bps: float
    is_profitable: bool


@dataclass
class CapacityCurveReport:
    symbol: str
    base_order_qty: float
    adv_qty: float
    daily_vol_bps: float
    gross_alpha_bps: float
    roundtrip_fee_bps: float
    min_hurdle_bps: float
    points: List[SizingScalePoint]
    capacity_ceiling_qty: float     # Maximum order size before self-impact violates hurdle
    capacity_ceiling_usd: float     # Maximum order value in USD
    max_sustainable_capital_usd: float


class CapacityCurveEngine:
    """
    Fits non-linear square-root market impact models across sizing multiples
    and computes maximum strategy capacity limits.
    """

    def __init__(
        self,
        symbol: str = "BTC/USDT",
        adv_qty: float = 15000.0,      # Average Daily Volume in units
        daily_vol_bps: float = 250.0,  # 2.5% daily volatility
        roundtrip_fee_bps: float = 2.4, # VIP maker/taker blend
        min_hurdle_bps: float = 1.0,    # Minimum acceptable net edge
        eta_constant: float = 0.142,   # Almgren-Chriss market impact coefficient
    ):
        self.symbol = symbol
        self.adv_qty = adv_qty
        self.daily_vol_bps = daily_vol_bps
        self.roundtrip_fee_bps = roundtrip_fee_bps
        self.min_hurdle_bps = min_hurdle_bps
        self.eta_constant = eta_constant

    def evaluate_scale_ladder(
        self,
        base_order_qty: float = 0.5,
        gross_alpha_bps: float = 5.0,
        asset_price: float = 65000.0,
        multipliers: Optional[List[float]] = None
    ) -> CapacityCurveReport:
        """Evaluates sizing ladder [1x, 2x, 5x, 10x] to model alpha decay curve."""
        multipliers = multipliers or [1.0, 2.0, 5.0, 10.0]
        points: List[SizingScalePoint] = []

        for m in multipliers:
            q = base_order_qty * m
            impact = calc_market_impact_bps(
                order_qty=q,
                adv_qty=self.adv_qty,
                daily_vol_bps=self.daily_vol_bps,
                eta_constant=self.eta_constant,
            )
            net_edge = gross_alpha_bps - impact - self.roundtrip_fee_bps
            points.append(
                SizingScalePoint(
                    multiplier=m,
                    order_qty=q,
                    gross_alpha_bps=gross_alpha_bps,
                    impact_bps=impact,
                    fee_bps=self.roundtrip_fee_bps,
                    net_edge_bps=net_edge,
                    is_profitable=(net_edge >= self.min_hurdle_bps),
                )
            )

        # Solve hard capacity ceiling Q*
        q_star = solve_capacity_ceiling_qty(
            gross_alpha_bps=gross_alpha_bps,
            fee_bps=self.roundtrip_fee_bps,
            min_hurdle_bps=self.min_hurdle_bps,
            adv_qty=self.adv_qty,
            daily_vol_bps=self.daily_vol_bps,
            eta_constant=self.eta_constant,
        )

        cap_usd = q_star * asset_price
        # Conservative 10x turnover assumption for max sustainable account equity
        max_capital_usd = cap_usd * 4.0

        return CapacityCurveReport(
            symbol=self.symbol,
            base_order_qty=base_order_qty,
            adv_qty=self.adv_qty,
            daily_vol_bps=self.daily_vol_bps,
            gross_alpha_bps=gross_alpha_bps,
            roundtrip_fee_bps=self.roundtrip_fee_bps,
            min_hurdle_bps=self.min_hurdle_bps,
            points=points,
            capacity_ceiling_qty=round(q_star, 4),
            capacity_ceiling_usd=round(cap_usd, 2),
            max_sustainable_capital_usd=round(max_capital_usd, 2),
        )
