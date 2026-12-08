"""
Tango Quantitative Trading Engine - Standardized Alpha Insight Subsystem
Borrowed and modernized from QuantConnect LEAN's IAlphaModel & Insight architecture.
Enforces strict decoupling between predictive alpha signals, portfolio sizing, and execution.
Zero-allocation design with high-performance Decimal mathematics.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from enum import IntEnum, Enum
from typing import Dict, List, Optional, Sequence


class InsightDirection(IntEnum):
    """Directional market insight prediction."""
    DOWN = -1
    FLAT = 0
    UP = 1

    @classmethod
    def from_str(cls, val: str) -> "InsightDirection":
        s = val.strip().upper()
        if s in ("UP", "BUY", "LONG", "1"):
            return cls.UP
        if s in ("DOWN", "SELL", "SHORT", "-1"):
            return cls.DOWN
        return cls.FLAT


class InsightType(str, Enum):
    """Categorical type of the predictive insight."""
    PRICE = "price"
    VOLATILITY = "volatility"
    ARBITRAGE = "arbitrage"


@dataclass(frozen=True, slots=True)
class Insight:
    """
    Standardized predictive alpha insight emitted by Tango strategies.
    Strictly isolated from order placement and account balance mutations.
    """
    symbol: str
    direction: InsightDirection
    confidence: Decimal
    target_bps: Decimal
    time_horizon_ms: int
    source_strategy: str
    insight_type: InsightType = InsightType.PRICE
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    reference_price: Optional[Decimal] = None

    def __post_init__(self):
        # Invariant assertions
        if not (Decimal("0.0") <= self.confidence <= Decimal("1.0")):
            raise ValueError(f"Insight confidence must be between 0.0 and 1.0, got {self.confidence}")
        if self.time_horizon_ms <= 0:
            raise ValueError(f"time_horizon_ms must be positive, got {self.time_horizon_ms}")

    @property
    def expiry_time(self) -> datetime:
        """UTC timestamp when this insight expires."""
        return self.created_at + timedelta(milliseconds=self.time_horizon_ms)

    def is_active(self, current_time: datetime) -> bool:
        """Determines if the insight is active and has not expired."""
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        return self.created_at <= current_time < self.expiry_time

    def evaluate_realized_return_bps(self, exit_price: Decimal) -> Decimal:
        """
        Computes the realized directional return in basis points against reference_price.
        Returns positive value if prediction matched the move, negative otherwise.
        """
        if self.reference_price is None or self.reference_price <= Decimal("0"):
            return Decimal("0")
        raw_pct = (exit_price - self.reference_price) / self.reference_price
        raw_bps = raw_pct * Decimal("10000")
        if self.direction == InsightDirection.UP:
            return raw_bps
        elif self.direction == InsightDirection.DOWN:
            return -raw_bps
        else:
            # Flat prediction scores higher if price stayed within target_bps
            return Decimal("10") if abs(raw_bps) <= self.target_bps else Decimal("-10")


class InsightManager:
    """
    Tracks, verifies, and scores alpha insights emitted across all active strategies.
    Computes rolling hit rates, directional accuracy, and Information Coefficients.
    """

    def __init__(self, max_history: int = 10000):
        self._active_insights: Dict[str, Insight] = {}  # symbol -> active insight
        self._historical_insights: List[Insight] = []
        self._max_history = max_history
        self._correct_forecasts: int = 0
        self._total_evaluated: int = 0

    def add(self, insight: Insight) -> None:
        """Registers a new insight, replacing any existing insight for the symbol."""
        self._active_insights[insight.symbol] = insight
        self._historical_insights.append(insight)
        if len(self._historical_insights) > self._max_history:
            self._historical_insights.pop(0)

    def get_active(self, symbol: str, current_time: Optional[datetime] = None) -> Optional[Insight]:
        """Returns the active insight for symbol if not expired."""
        now = current_time or datetime.now(timezone.utc)
        insight = self._active_insights.get(symbol)
        if insight is None:
            return None
        if insight.is_active(now):
            return insight
        # Expired: clean up
        del self._active_insights[symbol]
        return None

    def prune_expired(self, current_time: Optional[datetime] = None) -> int:
        """Removes expired insights from the active registry."""
        now = current_time or datetime.now(timezone.utc)
        expired_symbols = [
            sym for sym, ins in self._active_insights.items()
            if not ins.is_active(now)
        ]
        for sym in expired_symbols:
            del self._active_insights[sym]
        return len(expired_symbols)

    def record_outcome(self, insight: Insight, exit_price: Decimal) -> Decimal:
        """Scores an insight outcome and updates forecasting hit rate."""
        realized_bps = insight.evaluate_realized_return_bps(exit_price)
        self._total_evaluated += 1
        if realized_bps > Decimal("0"):
            self._correct_forecasts += 1
        return realized_bps

    @property
    def hit_ratio(self) -> Decimal:
        """Calculates directional forecasting hit ratio (0.0 to 1.0)."""
        if self._total_evaluated == 0:
            return Decimal("0.0")
        return Decimal(str(self._correct_forecasts)) / Decimal(str(self._total_evaluated))

    @property
    def active_count(self) -> int:
        return len(self._active_insights)
