"""
Minimal ROI Step Decay Table (Adapted from Freqtrade minimal_roi)
=================================================================
Implements a time-decaying target return hurdle for high-frequency scalping.

Concept:
- Early trade duration requires a large profit hurdle to exit (capturing fast breakouts).
- As holding duration increases, the profit hurdle decays (recycling capital from stalled trades).
- Enables aggressive capital rotation for micro-capital accounts ($30 start).
"""

from decimal import Decimal
from typing import Dict, Optional, Tuple


DEFAULT_ROI_TABLE: Dict[float, Decimal] = {
    0.0: Decimal("25.0"),    # 0s - 14s: requires ≥ +25.0 bps (+0.25%)
    15.0: Decimal("15.0"),   # 15s - 44s: requires ≥ +15.0 bps (+0.15%)
    45.0: Decimal("8.0"),    # 45s - 89s: requires ≥ +8.0 bps (+0.08%)
    90.0: Decimal("2.0"),    # 90s+: requires ≥ +2.0 bps (+0.02% / break-even)
}


class MinimalRoiDecayTable:
    def __init__(self, roi_table: Optional[Dict[float, Decimal]] = None):
        self._table = roi_table or DEFAULT_ROI_TABLE
        # Validate sorted keys
        self._sorted_keys = sorted(self._table.keys())

    def get_required_roi_bps(self, holding_time_sec: float) -> Optional[Decimal]:
        """
        Returns the active minimal ROI hurdle (in bps) for a given holding duration.
        Finds the highest time threshold in the table that is <= holding_time_sec.
        """
        if holding_time_sec < 0.0:
            holding_time_sec = 0.0

        matching_keys = [k for k in self._sorted_keys if k <= holding_time_sec]
        if not matching_keys:
            return None

        active_key = max(matching_keys)
        return self._table[active_key]

    def is_roi_reached(self, current_pnl_bps: Decimal, holding_time_sec: float) -> bool:
        """Checks if current profit meets or exceeds the duration-decayed hurdle."""
        required = self.get_required_roi_bps(holding_time_sec)
        if required is None:
            return False
        return current_pnl_bps >= required

    def evaluate_position(
        self,
        side: str,
        entry_price: Decimal,
        current_price: Decimal,
        holding_time_sec: float,
    ) -> Tuple[bool, Decimal, Decimal]:
        """
        Calculates PnL in bps and verifies whether minimal ROI has been reached.
        Returns:
            (is_reached: bool, current_pnl_bps: Decimal, required_roi_bps: Decimal)
        """
        if entry_price <= Decimal("0.0"):
            return False, Decimal("0.0"), Decimal("0.0")

        s = side.upper()
        if s in ("LONG", "BUY"):
            pnl_bps = ((current_price - entry_price) / entry_price) * Decimal("10000.0")
        else:  # SHORT / SELL
            pnl_bps = ((entry_price - current_price) / entry_price) * Decimal("10000.0")

        pnl_rounded = Decimal(str(round(pnl_bps, 2)))
        required = self.get_required_roi_bps(holding_time_sec)
        required_val = required if required is not None else Decimal("999999.0")

        return (pnl_rounded >= required_val), pnl_rounded, required_val
