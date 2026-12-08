"""
Tango Quantitative Trading Engine - Formulaic Micro-Alphas (Kakushadze 101 Alphas)
Borrowed and modernized from VNPY (VeighNa) vnpy.alpha Factor Engine.
Implements high-speed mathematical formulaic alpha expressions adapted for crypto tick
and microsecond scalping, emitting standardized Insight instances.
"""

from __future__ import annotations
import math
from decimal import Decimal
from typing import Optional
import numpy as np

from tango.core.insights import Insight, InsightDirection, InsightType
from tango.core.micro_bar_generator import RollingBarBuffer


class FormulaicMicroAlphaEngine:
    """
    Evaluates classic quantitative formulaic alphas (Kakushadze 2015)
    over rolling micro-bar buffers and emits directional predictive Insights.
    """

    def __init__(self, symbol: str, strategy_name: str = "formulaic_micro_alphas"):
        self.symbol = symbol
        self.strategy_name = strategy_name

    def evaluate_alpha_101(self, buffer: RollingBarBuffer) -> Optional[Insight]:
        """
        Alpha #101: (Close - Open) / ((High - Low) + 0.001)
        Measures intra-bar thrust efficiency.
        Values near +1.0 indicate aggressive buyer absorption; near -1.0 indicate seller exhaustion.
        """
        if buffer.count < 1:
            return None

        o = buffer.open_array[-1]
        h = buffer.high_array[-1]
        l = buffer.low_array[-1]
        c = buffer.close_array[-1]

        denom = (h - l) + 1e-4
        val = (c - o) / denom

        direction = InsightDirection.FLAT
        confidence = Decimal(str(round(min(abs(val), 1.0), 2)))
        target_bps = Decimal("15.0")

        if val > 0.60:
            direction = InsightDirection.UP
        elif val < -0.60:
            direction = InsightDirection.DOWN

        if direction == InsightDirection.FLAT:
            return None

        return Insight(
            symbol=self.symbol,
            direction=direction,
            confidence=confidence,
            target_bps=target_bps,
            time_horizon_ms=5000,
            source_strategy=f"{self.strategy_name}:alpha_101",
            reference_price=Decimal(str(round(c, 4))),
        )

    def evaluate_alpha_12(self, buffer: RollingBarBuffer) -> Optional[Insight]:
        """
        Alpha #12: sign(delta(Volume, 1)) * (-delta(Close, 1))
        Reversion signal when heavy volume surge accompanies a sharp price thrust.
        """
        if buffer.count < 2:
            return None

        vol_delta = buffer.volume_array[-1] - buffer.volume_array[-2]
        close_delta = buffer.close_array[-1] - buffer.close_array[-2]

        sign_vol = 1.0 if vol_delta > 0 else (-1.0 if vol_delta < 0 else 0.0)
        signal = sign_vol * (-close_delta)

        direction = InsightDirection.FLAT
        if signal > 0:
            direction = InsightDirection.UP
        elif signal < 0:
            direction = InsightDirection.DOWN

        if direction == InsightDirection.FLAT:
            return None

        return Insight(
            symbol=self.symbol,
            direction=direction,
            confidence=Decimal("0.70"),
            target_bps=Decimal("20.0"),
            time_horizon_ms=3000,
            source_strategy=f"{self.strategy_name}:alpha_12",
            reference_price=Decimal(str(round(buffer.close_array[-1], 4))),
        )

    def evaluate_alpha_41(self, buffer: RollingBarBuffer, threshold: float = 0.25) -> Optional[Insight]:
        """
        Alpha #41: sqrt(High * Low) - VWAP
        Geometric mean microprice spread vs execution VWAP benchmark.
        Positive value indicates price trading at a premium over volume anchor (fade short),
        Negative value indicates discount (buy dip).
        """
        if buffer.count < 10:
            return None

        h = buffer.high_array[-1]
        l = buffer.low_array[-1]
        geom_mean = math.sqrt(h * l)
        vwap_val = buffer.vwap(period=10)

        spread = geom_mean - vwap_val

        direction = InsightDirection.FLAT
        if spread > threshold:
            direction = InsightDirection.DOWN  # Mean-reversion fade
        elif spread < -threshold:
            direction = InsightDirection.UP    # Dip absorption

        if direction == InsightDirection.FLAT:
            return None

        return Insight(
            symbol=self.symbol,
            direction=direction,
            confidence=Decimal("0.65"),
            target_bps=Decimal("12.0"),
            time_horizon_ms=5000,
            source_strategy=f"{self.strategy_name}:alpha_41",
            reference_price=Decimal(str(round(buffer.close_array[-1], 4))),
        )
