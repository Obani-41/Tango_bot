"""
Tango Analytics: Regime-Segmented Sharpe & Win-Rate Attribution Engine.
Tags every trade entry with multi-dimensional market state variables:
- realized_vol_1m
- book_imbalance
- spread_bps
- funding_rate
- hour_of_day_UTC
- day_of_week

Evaluates Sharpe ratio, win rate, and profit factor per slice to automatically blacklist
consistently unprofitable market sessions (e.g. low-liquidity Sunday UTC evenings).
"""

from __future__ import annotations
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple


@dataclass
class TaggedTrade:
    trade_id: str
    strategy_id: str
    net_pnl: float
    net_bps: float
    realized_vol_1m: float       # In bps or annual %
    book_imbalance: float        # OBI [-1.0, 1.0]
    spread_bps: float            # Bid-Ask spread
    funding_rate: float          # 8h funding rate in bps
    hour_utc: int                # 0 - 23
    day_of_week: int             # 0=Monday, 6=Sunday
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class SegmentAttribution:
    segment_name: str
    trade_count: int
    win_rate: float
    avg_net_bps: float
    total_net_pnl: float
    sharpe_ratio: float
    profit_factor: float
    is_blacklisted: bool = False
    blacklist_reason: Optional[str] = None


class RegimeAttributionEngine:
    """
    Computes performance metrics across time windows and market regimes.
    Identifies negative-expectancy sessions and generates trading blacklists.
    """

    def __init__(
        self,
        min_segment_trades: int = 10,
        win_rate_hurdle: float = 0.45,
        sharpe_hurdle: float = 0.0,
    ):
        self.min_segment_trades = min_segment_trades
        self.win_rate_hurdle = win_rate_hurdle
        self.sharpe_hurdle = sharpe_hurdle
        self._trades: List[TaggedTrade] = []

    def record_trade(self, trade: TaggedTrade) -> None:
        self._trades.append(trade)

    def attribute_by_day_and_hour(self) -> Dict[str, SegmentAttribution]:
        """Segments performance by Day-of-Week and Hour-of-Day."""
        buckets: Dict[str, List[TaggedTrade]] = {}

        for t in self._trades:
            # Special check for low-liquidity Sunday evening UTC (Sunday 18-23)
            if t.day_of_week == 6 and t.hour_utc >= 18:
                key = "SUNDAY_EVENING_UTC_18_23"
            else:
                key = f"DAY_{t.day_of_week}_HOUR_{t.hour_utc:02d}"
            
            buckets.setdefault(key, []).append(t)

        results: Dict[str, SegmentAttribution] = {}
        for key, trades in buckets.items():
            results[key] = self._compute_attribution(key, trades)

        return results

    def attribute_by_vol_and_spread(self) -> Dict[str, SegmentAttribution]:
        """Segments performance by volatility and spread regimes."""
        buckets: Dict[str, List[TaggedTrade]] = {
            "LOW_VOL_TIGHT_SPREAD": [],
            "LOW_VOL_WIDE_SPREAD": [],
            "HIGH_VOL_TIGHT_SPREAD": [],
            "HIGH_VOL_WIDE_SPREAD": [],
        }

        for t in self._trades:
            high_vol = (t.realized_vol_1m > 15.0)
            wide_spread = (t.spread_bps > 3.0)

            if high_vol and wide_spread:
                buckets["HIGH_VOL_WIDE_SPREAD"].append(t)
            elif high_vol and not wide_spread:
                buckets["HIGH_VOL_TIGHT_SPREAD"].append(t)
            elif not high_vol and wide_spread:
                buckets["LOW_VOL_WIDE_SPREAD"].append(t)
            else:
                buckets["LOW_VOL_TIGHT_SPREAD"].append(t)

        results: Dict[str, SegmentAttribution] = {}
        for key, trades in buckets.items():
            results[key] = self._compute_attribution(key, trades)

        return results

    def get_blacklisted_windows(self) -> List[str]:
        """Returns list of session keys that fail hurdle requirements and must be gated."""
        all_attr = self.attribute_by_day_and_hour()
        blacklisted = []
        for name, attr in all_attr.items():
            if attr.is_blacklisted:
                blacklisted.append(name)
        return blacklisted

    def is_trading_allowed(self, dt_utc: Optional[datetime] = None) -> Tuple[bool, Optional[str]]:
        """Evaluates whether current UTC timestamp falls inside a blacklisted session."""
        now = dt_utc or datetime.now(timezone.utc)
        dow = now.weekday()
        hr = now.hour

        # Specific rule: Sunday evening low-liquidity window (Sunday 18:00 - 23:59 UTC)
        if dow == 6 and hr >= 18:
            return False, "BLACKOUT_WINDOW: Sunday Evening UTC Low-Liquidity Regime"

        key = f"DAY_{dow}_HOUR_{hr:02d}"
        all_attr = self.attribute_by_day_and_hour()
        if key in all_attr and all_attr[key].is_blacklisted:
            return False, f"BLACKOUT_WINDOW: Session {key} flagged with negative expectancy"

        return True, None

    def _compute_attribution(self, segment_name: str, trades: List[TaggedTrade]) -> SegmentAttribution:
        n = len(trades)
        if n == 0:
            return SegmentAttribution(segment_name, 0, 0.0, 0.0, 0.0, 0.0, 0.0, False)

        wins = [t for t in trades if t.net_bps > 0]
        losses = [t for t in trades if t.net_bps < 0]
        win_rate = len(wins) / n
        avg_net_bps = sum(t.net_bps for t in trades) / n
        total_pnl = sum(t.net_pnl for t in trades)

        gross_gain = sum(t.net_bps for t in wins)
        gross_loss = abs(sum(t.net_bps for t in losses))
        profit_factor = (gross_gain / gross_loss) if gross_loss > 0 else (99.0 if gross_gain > 0 else 1.0)

        # Annualized Sharpe (assuming 1m trades scaled to annualized)
        variance = sum((t.net_bps - avg_net_bps) ** 2 for t in trades) / (n if n == 1 else n - 1)
        stdev = math.sqrt(variance) if variance > 1e-9 else 1.0
        sharpe = (avg_net_bps / stdev) * math.sqrt(252 * 24 * 60) if stdev > 0 else 0.0

        is_blacklisted = False
        reason = None
        if n >= self.min_segment_trades:
            if win_rate < self.win_rate_hurdle or sharpe < self.sharpe_hurdle or avg_net_bps < 0.0:
                is_blacklisted = True
                reason = f"Unprofitable: Win Rate {win_rate*100:.1f}% < {self.win_rate_hurdle*100:.0f}% or Sharpe {sharpe:.2f} < 0"

        return SegmentAttribution(
            segment_name=segment_name,
            trade_count=n,
            win_rate=win_rate,
            avg_net_bps=avg_net_bps,
            total_net_pnl=total_pnl,
            sharpe_ratio=sharpe,
            profit_factor=profit_factor,
            is_blacklisted=is_blacklisted,
            blacklist_reason=reason,
        )
