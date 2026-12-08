"""
Tango Analytics: Sequential Probability Ratio Test (SPRT) & CUSUM Live Expectancy Drift Detector.
Monitors strategy trade returns in real time to detect alpha decay and regime collapse.
Automatically triggers a 50% position sizing haircut on warning, and pauses the strategy
if cumulative underperformance exceeds the critical boundary.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Any

from tango.core.fast_core import FastCusumDriftDetector


class DriftAction(str, Enum):
    NORMAL = "NORMAL"                         # Retain 100% position sizing
    DOWNGRADE_50 = "DOWNGRADE_50"             # Cut size by 50% due to alpha decay warning
    PAUSE_STRATEGY = "PAUSE_STRATEGY"         # Halt strategy execution


@dataclass
class TradeExpectancySample:
    trade_id: str
    strategy_id: str
    net_bps: float
    timestamp_ns: int


class StrategyExpectancyDriftGuard:
    """
    Continuous CUSUM & Page-Hinkley change-point detector for live strategy expectancy.
    """

    def __init__(
        self,
        strategy_id: str,
        target_mean_bps: float = 3.5,
        min_detectable_shift_bps: float = 1.5,
        warn_threshold: float = 8.0,
        halt_threshold: float = 18.0,
    ):
        self.strategy_id = strategy_id
        self.target_mean_bps = target_mean_bps
        self._native_cusum = FastCusumDriftDetector(
            target_mean_bps=target_mean_bps,
            min_shift_bps=min_detectable_shift_bps,
            warn_thresh=warn_threshold,
            halt_thresh=halt_threshold,
        )
        self._history: List[TradeExpectancySample] = []

    def on_trade_completed(self, trade_id: str, net_bps: float, timestamp_ns: int = 0) -> Dict[str, Any]:
        """Processes a completed trade and updates the CUSUM drift statistic."""
        self._history.append(TradeExpectancySample(trade_id, self.strategy_id, net_bps, timestamp_ns))
        status = self._native_cusum.update(net_bps)

        state_int = status["state"]
        if state_int == FastCusumDriftDetector.STATE_CRITICAL_HALT:
            action = DriftAction.PAUSE_STRATEGY
        elif state_int == FastCusumDriftDetector.STATE_WARNING_DOWNGRADE_50:
            action = DriftAction.DOWNGRADE_50
        else:
            action = DriftAction.NORMAL

        return {
            "strategy_id": self.strategy_id,
            "action": action.value,
            "size_multiplier": status["size_multiplier"],
            "cusum_statistic": status["cusum_stat"],
            "total_trades": status["trade_count"],
            "realized_mean_bps": status["realized_mean_bps"],
            "target_mean_bps": self.target_mean_bps,
        }

    def get_sizing_multiplier(self) -> float:
        """Returns the current governance sizing multiplier (1.0, 0.5, or 0.0)."""
        return self._native_cusum.get_status()["size_multiplier"]

    def reset(self) -> None:
        self._native_cusum = FastCusumDriftDetector(
            target_mean_bps=self.target_mean_bps,
        )
        self._history.clear()
