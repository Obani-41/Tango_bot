"""
Tango Quantitative Trading Engine - Active Pre-Trade Velocity & Risk Guard
Borrowed and modernized from VNPY (VeighNa) RiskManagerApp.
Protects a $30 micro-capital account from exchange API rate bans, high-frequency cancellation penalties,
fat-finger orders, and rapid duplicate order submissions before orders reach the gateway.
"""

from __future__ import annotations
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True, slots=True)
class PreTradeCheckResult:
    """Outcome of a pre-trade safety inspection."""
    passed: bool
    reason: str
    rejection_code: Optional[str] = None


class PreTradeRiskGuard:
    """
    Active pre-trade gatekeeper.
    Evaluates every outgoing OrderRequest against velocity, cancellation ratio,
    and capital allocation limits.
    """

    def __init__(
        self,
        max_orders_per_second: int = 10,
        max_cancellation_ratio: Decimal = Decimal("0.80"),  # Max 80% cancellations
        min_orders_for_cancel_check: int = 10,
        max_order_notional_pct: Decimal = Decimal("0.25"),  # Max 25% of account per order
        duplicate_window_seconds: float = 0.050,  # 50ms debounce
        max_price_deviation_bps: Decimal = Decimal("200.0"),  # 2.0% fat-finger limit
        max_daily_loss_pct: Decimal = Decimal("0.03"),  # 3.0% daily drawdown circuit breaker
    ):
        self.max_orders_per_second = max_orders_per_second
        self.max_cancellation_ratio = max_cancellation_ratio
        self.min_orders_for_cancel_check = min_orders_for_cancel_check
        self.max_order_notional_pct = max_order_notional_pct
        self.duplicate_window_seconds = duplicate_window_seconds
        self.max_price_deviation_bps = max_price_deviation_bps
        self.max_daily_loss_pct = max_daily_loss_pct

        # Internal state tracking
        self._order_timestamps: List[float] = []
        self._total_orders_submitted: int = 0
        self._total_orders_cancelled: int = 0
        self._recent_orders: Dict[str, float] = {}  # signature -> timestamp

    def validate_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        price: Decimal,
        quantity: Decimal,
        account_equity: Decimal,
        mid_price: Optional[Decimal] = None,
        daily_realized_loss: Decimal = Decimal("0"),
    ) -> PreTradeCheckResult:
        """
        Runs comprehensive pre-trade validation checks.
        Returns PreTradeCheckResult indicating whether the order is safe to dispatch.
        """
        now = time.monotonic()

        # 1. Zero or negative quantity / price invariant check
        if quantity <= Decimal("0.0"):
            return PreTradeCheckResult(False, "Invalid order quantity <= 0", "INVALID_QUANTITY")
        if order_type.lower() == "limit" and price <= Decimal("0.0"):
            return PreTradeCheckResult(False, "Invalid limit order price <= 0", "INVALID_PRICE")

        # 2. Maximum Single-Order Notional Check (Protects $30 capital from over-allocation)
        order_notional = price * quantity if price > Decimal("0") else (mid_price * quantity if mid_price else quantity)
        max_allowed_notional = account_equity * self.max_order_notional_pct
        if order_notional > max_allowed_notional:
            return PreTradeCheckResult(
                False,
                f"Order notional ${order_notional} exceeds max limit of ${max_allowed_notional} (25% equity)",
                "EXCEEDS_MAX_NOTIONAL",
            )

        # 2b. Fat-Finger Price Deviation Check (Protects against off-market limit quotes)
        if mid_price is not None and mid_price > Decimal("0") and price > Decimal("0"):
            dev_bps = (abs(price - mid_price) / mid_price) * Decimal("10000")
            if dev_bps > self.max_price_deviation_bps:
                return PreTradeCheckResult(
                    False,
                    f"Fat-finger price deviation ({dev_bps:.1f} bps) exceeds ceiling ({self.max_price_deviation_bps} bps)",
                    "FAT_FINGER_PRICE_DEVIATION",
                )

        # 2c. Daily Drawdown Circuit Breaker Check
        max_daily_loss = account_equity * self.max_daily_loss_pct
        if daily_realized_loss >= max_daily_loss:
            return PreTradeCheckResult(
                False,
                f"Daily realized loss (${daily_realized_loss}) breached drawdown limit (${max_daily_loss})",
                "DAILY_DRAWDOWN_LIMIT_BREACH",
            )

        # 3. Duplicate Order Debounce Filter (Catches rapid double-fire signals within 50ms)
        sig = f"{symbol}:{side.upper()}:{order_type.upper()}:{price}:{quantity}"
        last_time = self._recent_orders.get(sig)
        if last_time is not None and (now - last_time) < self.duplicate_window_seconds:
            return PreTradeCheckResult(False, f"Duplicate order detected within {self.duplicate_window_seconds*1000}ms", "DUPLICATE_ORDER")

        # 4. Order Rate Limit Throttle (Max N orders per rolling second)
        self._order_timestamps = [t for t in self._order_timestamps if (now - t) < 1.0]
        if len(self._order_timestamps) >= self.max_orders_per_second:
            return PreTradeCheckResult(
                False,
                f"Order velocity ({len(self._order_timestamps)}/s) exceeds throttle of {self.max_orders_per_second}/s",
                "RATE_LIMIT_EXCEEDED",
            )

        # 5. Cancellation Ratio Check (Protects against exchange cancellation penalty tiers)
        if self._total_orders_submitted >= self.min_orders_for_cancel_check:
            cancel_ratio = Decimal(str(self._total_orders_cancelled)) / Decimal(str(self._total_orders_submitted))
            if cancel_ratio >= self.max_cancellation_ratio:
                return PreTradeCheckResult(
                    False,
                    f"Cancellation ratio {cancel_ratio*100:.1f}% exceeds max allowed {self.max_cancellation_ratio*100:.1f}%",
                    "CANCELLATION_RATIO_BREACH",
                )

        # Update state upon successful validation
        self._order_timestamps.append(now)
        self._recent_orders[sig] = now
        self._total_orders_submitted += 1

        return PreTradeCheckResult(True, "Order passed all pre-trade safety checks")

    def record_cancellation(self) -> None:
        """Records an order cancellation event."""
        self._total_orders_cancelled += 1

    @property
    def cancellation_ratio(self) -> Decimal:
        if self._total_orders_submitted == 0:
            return Decimal("0.0")
        return Decimal(str(self._total_orders_cancelled)) / Decimal(str(self._total_orders_submitted))

    @property
    def total_submitted(self) -> int:
        return self._total_orders_submitted
