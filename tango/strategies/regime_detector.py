"""
Quantitative Market Regime Detector.
Uses ADX (Directional Movement), ATR (True Range), and Volatility Ratios
to classify the current market state and dynamically tune strategy weights.
"""

from __future__ import annotations
from collections import deque
from decimal import Decimal
from typing import Dict, List, Optional
import math

from tango.core.enums import RegimeType, StrategyArchetype
from tango.core.models import Bar


class QuantitativeRegimeDetector:
    def __init__(self, period: int = 14):
        self.period = period
        self._history: Dict[str, deque[Bar]] = {}
        self._current_regime: Dict[str, RegimeType] = {}

    def update(self, bar: Bar) -> RegimeType:
        sym = bar.symbol
        if sym not in self._history:
            self._history[sym] = deque(maxlen=self.period * 3)
        self._history[sym].append(bar)

        bars = list(self._history[sym])
        if len(bars) < self.period + 1:
            self._current_regime[sym] = RegimeType.RANGING
            return RegimeType.RANGING

        # Calculate True Range (TR) and Directional Movement (+DM, -DM)
        tr_list = []
        plus_dm_list = []
        minus_dm_list = []

        for i in range(1, len(bars)):
            curr = bars[i]
            prev = bars[i - 1]

            tr = max(
                curr.high - curr.low,
                abs(curr.high - prev.close),
                abs(curr.low - prev.close),
            )
            tr_list.append(float(tr))

            up_move = float(curr.high - prev.high)
            down_move = float(prev.low - curr.low)

            if up_move > down_move and up_move > 0:
                plus_dm_list.append(up_move)
            else:
                plus_dm_list.append(0.0)

            if down_move > up_move and down_move > 0:
                minus_dm_list.append(down_move)
            else:
                minus_dm_list.append(0.0)

        # Smoothed ATR & ADX
        recent_tr = tr_list[-self.period:]
        atr = sum(recent_tr) / self.period
        baseline_atr = sum(tr_list) / len(tr_list) if tr_list else atr

        plus_dm = sum(plus_dm_list[-self.period:])
        minus_dm = sum(minus_dm_list[-self.period:])
        denom = plus_dm + minus_dm
        dx = (abs(plus_dm - minus_dm) / denom * 100.0) if denom > 0 else 20.0
        adx = dx  # Exponential smoothing approximation over rolling window

        # Calculate price slope
        c_first = float(bars[-self.period].close)
        c_last = float(bars[-1].close)
        slope = (c_last - c_first) / c_first if c_first > 0 else 0.0

        # Classify Regime
        if adx >= 25.0:
            if slope > 0.001:
                regime = RegimeType.TRENDING_UP
            elif slope < -0.001:
                regime = RegimeType.TRENDING_DOWN
            else:
                regime = RegimeType.RANGING
        else:
            vol_ratio = atr / baseline_atr if baseline_atr > 0 else 1.0
            if vol_ratio > 1.6:
                regime = RegimeType.HIGH_VOLATILITY
            elif vol_ratio < 0.7:
                regime = RegimeType.LOW_VOLATILITY
            else:
                regime = RegimeType.RANGING

        self._current_regime[sym] = regime
        return regime

    def get_regime(self, symbol: str) -> RegimeType:
        return self._current_regime.get(symbol, RegimeType.RANGING)

    def get_archetype_weight(self, archetype: StrategyArchetype, regime: RegimeType) -> float:
        """
        Dynamically adjusts strategy weight based on prevailing market regime.
        Pure Market Making is paused (0.0 weight) during HIGH_VOLATILITY to prevent toxic adverse fills.
        """
        matrix = {
            RegimeType.TRENDING_UP: {
                StrategyArchetype.TREND_FOLLOWING: 1.4,
                StrategyArchetype.SCALPING: 1.3,
                StrategyArchetype.MEAN_REVERSION: 0.4,
                StrategyArchetype.MARKET_MAKING: 0.5,
                StrategyArchetype.ARBITRAGE: 1.0,
            },
            RegimeType.TRENDING_DOWN: {
                StrategyArchetype.TREND_FOLLOWING: 1.4,
                StrategyArchetype.SCALPING: 1.3,
                StrategyArchetype.MEAN_REVERSION: 0.4,
                StrategyArchetype.MARKET_MAKING: 0.5,
                StrategyArchetype.ARBITRAGE: 1.0,
            },
            RegimeType.RANGING: {
                StrategyArchetype.TREND_FOLLOWING: 0.4,
                StrategyArchetype.SCALPING: 1.1,
                StrategyArchetype.MEAN_REVERSION: 1.5,
                StrategyArchetype.MARKET_MAKING: 1.4,
                StrategyArchetype.ARBITRAGE: 1.1,
            },
            RegimeType.HIGH_VOLATILITY: {
                StrategyArchetype.TREND_FOLLOWING: 1.3,
                StrategyArchetype.SCALPING: 1.4,
                StrategyArchetype.MEAN_REVERSION: 0.2,
                StrategyArchetype.MARKET_MAKING: 0.0,  # CRITICAL: PAUSE PMM
                StrategyArchetype.ARBITRAGE: 1.5,
            },
            RegimeType.LOW_VOLATILITY: {
                StrategyArchetype.TREND_FOLLOWING: 0.5,
                StrategyArchetype.SCALPING: 1.2,
                StrategyArchetype.MEAN_REVERSION: 1.2,
                StrategyArchetype.MARKET_MAKING: 1.3,
                StrategyArchetype.ARBITRAGE: 0.8,
            },
        }
        return matrix.get(regime, {}).get(archetype, 1.0)
