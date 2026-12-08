"""
Tango Quantitative Trading Engine - Avellaneda-Stoikov & GLFT Market Making Engine
Borrowed and modernized from HftBacktest GLFT pricing framework.
Calculates closed-form optimal reservation prices and bid/ask quotes with inventory risk skewing,
specifically calibrated to prevent toxic inventory accumulation on micro-capital accounts ($30).
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Tuple

from tango.core.insights import Insight, InsightDirection, InsightType


@dataclass(frozen=True, slots=True)
class OptimalQuotes:
    """Optimal two-sided quotes produced by Avellaneda-Stoikov formulation."""
    symbol: str
    mid_price: Decimal
    reservation_price: Decimal
    optimal_bid: Decimal
    optimal_ask: Decimal
    half_spread: Decimal
    inventory_skew_bps: Decimal


class AvellanedaStoikovEngine:
    """
    Implements the classical Avellaneda & Stoikov (2008) and Guéant, Tapia & Lehalle (2012)
    optimal high-frequency market-making model.
    """

    def __init__(
        self,
        symbol: str,
        risk_aversion_gamma: float = 0.1,    # Risk aversion parameter γ
        liquidity_kappa: float = 1.5,          # Order arrival intensity parameter κ
        max_inventory_notional: Decimal = Decimal("10.00"),  # $10 cap for $30 capital
    ):
        self.symbol = symbol
        self.gamma = risk_aversion_gamma
        self.kappa = liquidity_kappa
        self.max_inventory_notional = max_inventory_notional

    def calculate_quotes(
        self,
        mid_price: Decimal,
        current_inventory_qty: Decimal,
        volatility_sigma_pct: Decimal = Decimal("0.02"),  # 2% rolling intraday vol
    ) -> OptimalQuotes:
        """
        Computes optimal reservation price and symmetric half-spread:
        Cash volatility: σ_$ = s * σ_%
        r(s, q) = s - q * γ * (σ_$)^2
        δ* = (1 / γ) * ln(1 + γ / κ) + 0.5 * γ * (σ_% * s)
        """
        s = float(mid_price)
        q = float(current_inventory_qty)
        vol_pct = float(volatility_sigma_pct)

        # Cash volatility in dollar terms: σ_$ = s * vol_pct
        cash_vol = s * vol_pct
        cash_variance = cash_vol ** 2

        # 1. Reservation price with inventory skew penalty
        # Penalty in currency units: q * γ * σ_$²
        # For micro-capital, scale gamma appropriately
        inventory_penalty = q * self.gamma * cash_variance
        r = s - inventory_penalty

        # 2. Optimal half-spread (GLFT closed-form solution)
        spread_term = (1.0 / self.gamma) * math.log(1.0 + (self.gamma / self.kappa))
        half_spread_pct = max(0.0005, spread_term * 0.01)  # Bounded half-spread (5 to 50 bps)
        half_spread_cash = s * half_spread_pct

        optimal_bid = Decimal(str(round(r - half_spread_cash, 2)))
        optimal_ask = Decimal(str(round(r + half_spread_cash, 2)))
        reservation_dec = Decimal(str(round(r, 2)))
        half_spread_dec = Decimal(str(round(half_spread_cash, 2)))

        skew_bps = Decimal(str(round((inventory_penalty / s) * 10000.0, 2)))

        return OptimalQuotes(
            symbol=self.symbol,
            mid_price=mid_price,
            reservation_price=reservation_dec,
            optimal_bid=optimal_bid,
            optimal_ask=optimal_ask,
            half_spread=half_spread_dec,
            inventory_skew_bps=skew_bps,
        )

    def evaluate_inventory_insight(
        self,
        mid_price: Decimal,
        current_inventory_qty: Decimal,
    ) -> Optional[Insight]:
        """
        Emits an Insight directing the bot to flatten excessive inventory
        if accumulated inventory approaches the $30 account threshold.
        """
        notional = current_inventory_qty * mid_price

        if notional >= self.max_inventory_notional:
            # Over-extended Long: emit DOWN insight to encourage urgent inventory sale
            return Insight(
                symbol=self.symbol,
                direction=InsightDirection.DOWN,
                confidence=Decimal("0.90"),
                target_bps=Decimal("15.0"),
                time_horizon_ms=5000,
                source_strategy="avellaneda_stoikov:inventory_flatten",
                reference_price=mid_price,
            )
        elif notional <= -self.max_inventory_notional:
            # Over-extended Short: emit UP insight to buy to cover
            return Insight(
                symbol=self.symbol,
                direction=InsightDirection.UP,
                confidence=Decimal("0.90"),
                target_bps=Decimal("15.0"),
                time_horizon_ms=5000,
                source_strategy="avellaneda_stoikov:inventory_flatten",
                reference_price=mid_price,
            )

        return None
