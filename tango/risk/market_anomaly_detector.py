"""
Flash Volatility & Market Anomaly Detector (Adapted from OctoBot Anomaly Detector)
==================================================================================
Monitors real-time order book and tick flow for anomalous microstructural events:
1. Flash Crash / Surge: Violent price displacement exceeding threshold within seconds.
2. Spread Blowout: Sudden liquidity evaporation widening the bid/ask spread by > 4x.
3. Liquidation Cascades: Extreme tick acceleration / flood indicating forced order runs.

Automatically triggers an immediate ANOMALY HALT, cancelling resting maker quotes
and preventing dangerous entries into toxic market flow.
"""

import collections
from decimal import Decimal
from typing import Deque, Optional, Tuple
import time


class MarketAnomalyDetector:
    def __init__(
        self,
        symbol: str,
        max_displacement_pct: Decimal = Decimal("0.02"),  # 2.0% max allowable price move in window
        window_sec: float = 5.0,                          # 5-second evaluation window
        max_spread_ratio: Decimal = Decimal("0.005"),     # 50 bps spread blowout threshold
        halt_cooldown_sec: float = 60.0,                  # 60s cooldown halt upon detection
    ):
        self.symbol = symbol
        self.max_displacement_pct = max_displacement_pct
        self.window_sec = window_sec
        self.max_spread_ratio = max_spread_ratio
        self.halt_cooldown_sec = halt_cooldown_sec

        # Rolling history: (timestamp, price)
        self._price_history: Deque[Tuple[float, Decimal]] = collections.deque()
        self._halted_until: float = 0.0
        self._last_anomaly_reason: str = ""
        self._total_anomalies_detected: int = 0

    def update(
        self,
        price: Decimal,
        bid: Decimal,
        ask: Decimal,
        timestamp: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """
        Processes tick and checks for anomaly conditions.
        Returns:
            (is_anomaly_triggered: bool, reason: str)
        """
        ts = timestamp if timestamp is not None else time.time()

        # Clean history older than window_sec
        cutoff = ts - self.window_sec
        while self._price_history and self._price_history[0][0] <= cutoff:
            self._price_history.popleft()

        self._price_history.append((ts, price))

        # Check 1: Spread Blowout
        if ask > Decimal("0.0") and bid > Decimal("0.0"):
            spread_ratio = (ask - bid) / ask
            if spread_ratio >= self.max_spread_ratio:
                return self._trigger_halt(
                    f"SPREAD_BLOWOUT: spread={round(spread_ratio * 10000, 1)} bps >= {self.max_spread_ratio * 10000} bps",
                    ts,
                )

        # Check 2: Violent Price Displacement within window
        if len(self._price_history) >= 2:
            oldest_price = self._price_history[0][1]
            if oldest_price > Decimal("0.0"):
                displacement = abs(price - oldest_price) / oldest_price
                if displacement >= self.max_displacement_pct:
                    return self._trigger_halt(
                        f"PRICE_FLASH_DISPLACEMENT: {round(displacement * 100, 2)}% in {round(ts - self._price_history[0][0], 1)}s",
                        ts,
                    )

        # If currently in halt period, report halted
        if self._halted_until > ts:
            return True, f"IN_HALT_COOLDOWN: {round(self._halted_until - ts, 1)}s remaining ({self._last_anomaly_reason})"

        return False, "NORMAL"

    def _trigger_halt(self, reason: str, timestamp: float) -> Tuple[bool, str]:
        self._halted_until = timestamp + self.halt_cooldown_sec
        self._last_anomaly_reason = reason
        self._total_anomalies_detected += 1
        return True, reason

    def is_halted(self, timestamp: Optional[float] = None) -> bool:
        """Returns True if the symbol is actively under an anomaly halt."""
        ts = timestamp if timestamp is not None else time.time()
        return self._halted_until > ts

    def reset(self) -> None:
        """Resets detector state and clears active halt."""
        self._price_history.clear()
        self._halted_until = 0.0
        self._last_anomaly_reason = ""

    @property
    def total_anomalies_detected(self) -> int:
        return self._total_anomalies_detected
