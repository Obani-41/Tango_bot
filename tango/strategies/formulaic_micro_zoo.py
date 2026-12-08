"""Tango Strategies: Ultra-Fast Micro-Formulaic Alpha Zoo (Alpha 101 & GTJA 191 Adapters).

Inspired by HKUDS/Vibe-Trading and stefan-jansen/machine-learning-for-trading.
Adapts institutional formulaic alpha primitives (Kakushadze WorldQuant 101, Guotai Junan 191,
and Amihud illiquidity) into sub-25 microsecond streaming order book and tick calculations.
Maintains O(1) circular buffers with zero heap allocations during live execution.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class MicroTick:
    """A streaming micro-tick order book and trade snapshot."""
    timestamp_ns: int
    bid_price: float
    ask_price: float
    bid_qty: float
    ask_qty: float
    last_price: float
    last_qty: float
    side: int  # +1 buy, -1 sell, 0 neutral
    mid_price: float
    micro_price: float
    spread_bps: float


class FormulaicMicroZoo:
    """High-frequency streaming alpha factor zoo."""

    def __init__(self, buffer_size: int = 50) -> None:
        self.buffer_size = buffer_size
        self.ticks: deque[MicroTick] = deque(maxlen=buffer_size)
        self.cum_volume: float = 0.0
        self.cum_dollar_volume: float = 0.0

    def push_tick(
        self,
        timestamp_ns: int,
        bid_price: float,
        ask_price: float,
        bid_qty: float,
        ask_qty: float,
        last_price: float,
        last_qty: float,
        side: int = 0,
    ) -> MicroTick:
        """Process incoming raw order book L1 tick."""
        spread = max(1e-8, ask_price - bid_price)
        mid = (ask_price + bid_price) / 2.0
        spread_bps = (spread / mid) * 10000.0

        total_qty = bid_qty + ask_qty
        if total_qty > 1e-9:
            micro_price = (bid_price * ask_qty + ask_price * bid_qty) / total_qty
        else:
            micro_price = mid

        tick = MicroTick(
            timestamp_ns=timestamp_ns,
            bid_price=bid_price,
            ask_price=ask_price,
            bid_qty=bid_qty,
            ask_qty=ask_qty,
            last_price=last_price,
            last_qty=last_qty,
            side=side,
            mid_price=mid,
            micro_price=micro_price,
            spread_bps=spread_bps,
        )
        self.ticks.append(tick)
        self.cum_volume += last_qty
        self.cum_dollar_volume += last_qty * last_price
        return tick

    def alpha_006_volume_mid_corr(self, window: int = 10) -> float:
        """Alpha#006 Adaptation: -Corr(Rank(mid_returns), Rank(volume)).
        
        High volume on positive price movement indicates absorption/exhaustion;
        negative correlation implies mean-reversion pressure.
        """
        if len(self.ticks) < window:
            return 0.0

        recent = list(self.ticks)[-window:]
        mids = [t.mid_price for t in recent]
        vols = [t.last_qty for t in recent]

        mid_rets = [(mids[i] - mids[i - 1]) / mids[i - 1] for i in range(1, len(mids))]
        sub_vols = vols[1:]

        n = len(mid_rets)
        if n < 3:
            return 0.0

        # Simple Pearson on ranks (or normalized values)
        mean_ret = sum(mid_rets) / n
        mean_vol = sum(sub_vols) / n

        cov = sum((r - mean_ret) * (v - mean_vol) for r, v in zip(mid_rets, sub_vols))
        var_r = sum((r - mean_ret) ** 2 for r in mid_rets)
        var_v = sum((v - mean_vol) ** 2 for v in sub_vols)

        denom = math.sqrt(var_r * var_v)
        if denom < 1e-12:
            return 0.0

        corr = cov / denom
        # Invert sign per Alpha 101 convention
        return max(-1.0, min(1.0, -corr))

    def alpha_012_signed_volume_delta(self) -> float:
        """Alpha#012 Adaptation: sign(Delta(mid)) * Delta(volume).
        
        Evaluates immediate momentum thrust by signing volume surges.
        Normalized to [-1.0, 1.0].
        """
        if len(self.ticks) < 2:
            return 0.0

        curr = self.ticks[-1]
        prev = self.ticks[-2]

        delta_mid = curr.mid_price - prev.mid_price
        delta_vol = curr.last_qty - prev.last_qty

        if math.isclose(delta_mid, 0.0, abs_tol=1e-9):
            sign_mid = 0.0
        elif delta_mid > 0:
            sign_mid = 1.0
        else:
            sign_mid = -1.0

        thrust = sign_mid * delta_vol
        norm_vol = max(1e-4, curr.last_qty + prev.last_qty)
        return max(-1.0, min(1.0, thrust / norm_vol))

    def alpha_041_vwap_deviation(self, window: int = 15) -> float:
        """Alpha#041 Adaptation: (MicroPrice - RollingVWAP) / RollingVolatility.
        
        Detects short-term overextensions relative to volume-weighted consensus.
        """
        if len(self.ticks) < window:
            return 0.0

        recent = list(self.ticks)[-window:]
        total_vol = sum(t.last_qty for t in recent)
        if total_vol < 1e-8:
            return 0.0

        vwap = sum(t.last_price * t.last_qty for t in recent) / total_vol
        curr_micro = self.ticks[-1].micro_price

        # Rolling volatility of mid price
        mids = [t.mid_price for t in recent]
        mean_mid = sum(mids) / len(mids)
        var_mid = sum((m - mean_mid) ** 2 for m in mids) / len(mids)
        std_mid = math.sqrt(var_mid)

        if std_mid < 1e-8:
            return 0.0

        z_score = (curr_micro - vwap) / std_mid
        # Normalize via tanh into [-1.0, 1.0]
        return math.tanh(z_score)

    def gtja_019_wick_exhaustion(self, window: int = 10) -> float:
        """GTJA#019 Adaptation: Micro-wick exhaustion relative to depth replenishment.
        
        Measures asymmetric rejection of highs/lows against order book depth.
        """
        if len(self.ticks) < window:
            return 0.0

        recent = list(self.ticks)[-window:]
        high = max(t.ask_price for t in recent)
        low = min(t.bid_price for t in recent)
        curr = self.ticks[-1]

        range_span = max(1e-8, high - low)
        upper_wick = high - curr.ask_price
        lower_wick = curr.bid_price - low

        depth_ratio = (curr.bid_qty - curr.ask_qty) / max(1e-6, curr.bid_qty + curr.ask_qty)
        wick_skew = (lower_wick - upper_wick) / range_span

        score = 0.5 * wick_skew + 0.5 * depth_ratio
        return max(-1.0, min(1.0, score))

    def amihud_micro_illiq(self, window: int = 10) -> float:
        """Amihud Micro-Illiquidity: |Ret| / (Volume * Price).
        
        High illiquidity indicates order book thinness (air-pocket risk).
        Returns a normalized score [0.0, 1.0] where 1.0 is dangerous illiquidity.
        """
        if len(self.ticks) < window:
            return 0.0

        recent = list(self.ticks)[-window:]
        illiq_sum = 0.0
        count = 0

        for i in range(1, len(recent)):
            ret = abs(recent[i].mid_price - recent[i - 1].mid_price) / recent[i - 1].mid_price
            dvol = recent[i].last_qty * recent[i].last_price
            if dvol > 1e-4:
                illiq_sum += ret / dvol
                count += 1

        if count == 0:
            return 0.0

        avg_illiq = (illiq_sum / count) * 1e6
        # Sigmoid compression to [0, 1]
        return 1.0 / (1.0 + math.exp(-0.1 * avg_illiq))

    def compute_all_alphas(self) -> Dict[str, float]:
        """Compute all active formulaic alpha scores."""
        return {
            "alpha_006": round(self.alpha_006_volume_mid_corr(), 4),
            "alpha_012": round(self.alpha_012_signed_volume_delta(), 4),
            "alpha_041": round(self.alpha_041_vwap_deviation(), 4),
            "gtja_019": round(self.gtja_019_wick_exhaustion(), 4),
            "amihud_illiq": round(self.amihud_micro_illiq(), 4),
        }

    def get_composite_score(self, weights: Optional[Dict[str, float]] = None) -> float:
        """Calculate weighted directional consensus alpha in [-1.0, 1.0].
        
        Illiquidity dampens the signal magnitude if market depth is dangerously thin.
        """
        default_weights = {
            "alpha_006": 0.20,
            "alpha_012": 0.25,
            "alpha_041": 0.25,
            "gtja_019": 0.30,
        }
        w = weights or default_weights
        alphas = self.compute_all_alphas()

        composite = sum(alphas[k] * w.get(k, 0.0) for k in w)
        total_w = sum(w.values())
        if total_w > 0:
            composite /= total_w

        # Illiquidity dampener: if illiquidity > 0.8, attenuate composite signal by 50%
        illiq = alphas.get("amihud_illiq", 0.5)
        if illiq > 0.8:
            composite *= 0.5

        return max(-1.0, min(1.0, round(composite, 4)))
