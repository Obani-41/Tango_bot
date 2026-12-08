"""
Intraday Peak Profit Drawdown Guard (Adapted from WonderTrader WtSimpleRiskMon)
==============================================================================
Monitors intraday floating equity and dynamically throttles trading risk
when a profitable trading session experiences a sharp drawdown from its peak.

Rules:
1. Activation Boundary: Once intraday peak profit exceeds `activation_gain_pct`
   (e.g., +3.0% on account), profit preservation mode is activated.
2. Soft Throttle Boundary: If floating equity retraces by more than `max_drawdown_ratio`
   (e.g., giving back ≥ 25% of the day's peak profit), volume scaling is cut to `throttled_risk_scale` (30%).
3. Hard Circuit Breaker: If equity surrenders ≥ `hard_halt_ratio` (50% of peak profit),
   trading is halted for the remainder of the session to lock in accumulated compounding.
"""

from decimal import Decimal
from typing import Dict, Optional, Tuple
import time


class IntradayPeakDrawdownGuard:
    def __init__(
        self,
        base_capital: Decimal = Decimal("30.00"),
        activation_gain_pct: Decimal = Decimal("0.03"),     # +3.0% gain activates guard
        max_drawdown_ratio: Decimal = Decimal("0.25"),       # 25% of profit given back -> THROTTLE
        hard_halt_ratio: Decimal = Decimal("0.50"),          # 50% of profit given back -> HALT
        throttled_risk_scale: Decimal = Decimal("0.30"),     # Scale sizing to 30%
    ):
        self.opening_balance = base_capital
        self.current_balance = base_capital
        self.peak_balance = base_capital

        self.activation_gain_pct = activation_gain_pct
        self.max_drawdown_ratio = max_drawdown_ratio
        self.hard_halt_ratio = hard_halt_ratio
        self.throttled_risk_scale = throttled_risk_scale

        self.status = "NORMAL"  # "NORMAL", "THROTTLED", "HALTED"
        self.volume_scale = Decimal("1.0")
        self.last_update_ts = time.time()

    def reset_session(self, opening_balance: Optional[Decimal] = None) -> None:
        """Resets session baseline equity at the start of a new trading day."""
        if opening_balance is not None and opening_balance > Decimal("0.0"):
            self.opening_balance = opening_balance
        self.current_balance = self.opening_balance
        self.peak_balance = self.opening_balance
        self.status = "NORMAL"
        self.volume_scale = Decimal("1.0")
        self.last_update_ts = time.time()

    def update_balance(
        self,
        current_equity: Decimal,
        timestamp: Optional[float] = None,
    ) -> Tuple[str, Decimal]:
        """
        Updates current equity, calculates drawdown from peak, and adjusts volume scaling.
        Returns:
            (status: str, volume_scale: Decimal)
        """
        self.current_balance = current_equity
        self.last_update_ts = timestamp if timestamp is not None else time.time()

        # Update intraday high-water mark
        if current_equity > self.peak_balance:
            self.peak_balance = current_equity

        # If already hard-halted, remain halted for the session
        if self.status == "HALTED":
            return self.status, self.volume_scale

        peak_profit = self.peak_balance - self.opening_balance
        min_required_profit = self.opening_balance * self.activation_gain_pct

        # Check if intraday profit reached activation boundary
        if peak_profit >= min_required_profit and peak_profit > Decimal("0.0"):
            profit_giveback = self.peak_balance - current_equity
            giveback_ratio = max(Decimal("0.0"), profit_giveback / peak_profit)

            if giveback_ratio >= self.hard_halt_ratio:
                self.status = "HALTED"
                self.volume_scale = Decimal("0.0")
            elif giveback_ratio >= self.max_drawdown_ratio:
                self.status = "THROTTLED"
                self.volume_scale = self.throttled_risk_scale
            else:
                self.status = "NORMAL"
                self.volume_scale = Decimal("1.0")
        else:
            self.status = "NORMAL"
            self.volume_scale = Decimal("1.0")

        return self.status, self.volume_scale

    def get_metrics(self) -> Dict:
        peak_profit = max(Decimal("0.0"), self.peak_balance - self.opening_balance)
        giveback = max(Decimal("0.0"), self.peak_balance - self.current_balance)
        giveback_pct = (giveback / peak_profit * Decimal("100.0")) if peak_profit > Decimal("0.0") else Decimal("0.0")

        return {
            "opening_balance": self.opening_balance,
            "current_balance": self.current_balance,
            "peak_balance": self.peak_balance,
            "peak_profit": peak_profit,
            "profit_giveback": giveback,
            "giveback_ratio_pct": Decimal(str(round(giveback_pct, 1))),
            "status": self.status,
            "volume_scale": self.volume_scale,
        }
