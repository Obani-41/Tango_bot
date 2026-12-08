"""
Dynamic Pairlist & Spread Filter (Adapted from Freqtrade SpreadFilter & VolumePairList)
=====================================================================================
Evaluates candidate trading pairs against real-time liquidity and spread thresholds.

Guarantees:
1. Rejects pairs with wide bid/ask spreads that would erode maker/taker edge.
2. Filters out sub-penny illiquid coins prone to precision rounding errors.
3. Enforces 24h quote volume floors to ensure deep order-book liquidity.
"""

from decimal import Decimal
from typing import Dict, List, Optional, Tuple


class DynamicPairlistFilter:
    def __init__(
        self,
        max_spread_ratio: Decimal = Decimal("0.0010"),   # 10 bps (0.10%) max allowable spread
        min_24h_volume_quote: Decimal = Decimal("500000.0"),  # $500,000 min 24h volume
        min_price: Decimal = Decimal("0.0001"),          # Minimum price threshold
    ):
        self.max_spread_ratio = max_spread_ratio
        self.min_24h_volume_quote = min_24h_volume_quote
        self.min_price = min_price

    def validate_pair(
        self,
        symbol: str,
        bid: Decimal,
        ask: Decimal,
        volume_24h: Optional[Decimal] = None,
    ) -> Tuple[bool, str, Decimal]:
        """
        Validates a trading pair's real-time spread and volume.
        Returns:
            (is_valid: bool, reason: str, spread_bps: Decimal)
        """
        if bid <= Decimal("0.0") or ask <= Decimal("0.0"):
            return False, "INVALID_PRICES", Decimal("0.0")

        if ask < bid:
            return False, "CROSSED_ORDER_BOOK", Decimal("0.0")

        # 1. Price Floor Check
        if bid < self.min_price:
            return False, f"PRICE_BELOW_MIN: {bid} < {self.min_price}", Decimal("0.0")

        # 2. Spread Ratio Check
        spread = ask - bid
        spread_ratio = spread / ask
        spread_bps = Decimal(str(round(spread_ratio * Decimal("10000.0"), 2)))

        if spread_ratio > self.max_spread_ratio:
            return (
                False,
                f"SPREAD_TOO_WIDE: {spread_bps} bps > {self.max_spread_ratio * 10000} bps",
                spread_bps,
            )

        # 3. 24h Volume Floor Check
        if volume_24h is not None and volume_24h < self.min_24h_volume_quote:
            return (
                False,
                f"VOLUME_TOO_LOW: {volume_24h} < {self.min_24h_volume_quote}",
                spread_bps,
            )

        return True, "PASSED", spread_bps

    def filter_universe(self, candidates: List[Dict]) -> List[Dict]:
        """
        Filters a universe of candidates, annotating each with spread and returning
        only qualified pairs sorted by tightest spread.
        Each candidate dict must contain: 'symbol', 'bid', 'ask', optional 'volume_24h'.
        """
        qualified = []
        for cand in candidates:
            symbol = cand["symbol"]
            bid = Decimal(str(cand["bid"]))
            ask = Decimal(str(cand["ask"]))
            vol = Decimal(str(cand["volume_24h"])) if "volume_24h" in cand else None

            is_valid, reason, spread_bps = self.validate_pair(symbol, bid, ask, vol)
            if is_valid:
                entry = dict(cand)
                entry["spread_bps"] = spread_bps
                qualified.append(entry)

        # Sort by tightest spread ascending
        qualified.sort(key=lambda x: x["spread_bps"])
        return qualified
