"""
Realistic Market Data Generator for Backtesting and Paper-Trading Replay.
Generates multi-asset price action with realistic volatility, regime shifts, and tick noise.
Supports Crypto (BTC, ETH, SOL), Metals (XAU, XAG), Forex (EUR, GBP, JPY), and Synthetics (R_75).
"""

from __future__ import annotations
import math
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List

from tango.core.models import Bar, Tick, OrderBook, OrderBookLevel, utc_now
from tango.core.enums import ExchangeId


def generate_synthetic_bars(
    symbol: str = "BTC/USDT",
    bar_count: int = 500,
    timeframe_minutes: int = 1,
    start_price: Optional[float] = None,
    volatility: float = 0.0015,
) -> List[Bar]:
    """Generates realistic OHLCV bars with Brownian drift and regime clustering."""
    if start_price is None:
        if "BTC" in symbol:
            start_price = 67400.0
        elif "ETH" in symbol:
            start_price = 3450.0
        elif "SOL" in symbol:
            start_price = 165.0
        elif "XAU" in symbol:
            start_price = 2735.0
        elif "XAG" in symbol:
            start_price = 33.50
        elif "EUR" in symbol:
            start_price = 1.0850
        elif "GBP" in symbol:
            start_price = 1.2980
        elif "75" in symbol:
            start_price = 341200.0
        else:
            start_price = 100.0

    current_price = start_price
    bars: List[Bar] = []
    base_time = utc_now() - timedelta(minutes=bar_count * timeframe_minutes)

    drift = 0.00005
    for i in range(bar_count):
        # Regime clustering: alternating micro-trends and choppy ranges
        regime_factor = math.sin(i / 30.0) * 0.0003
        shock = random.gauss(0, volatility)
        ret = drift + regime_factor + shock

        open_p = current_price
        close_p = open_p * (1.0 + ret)
        high_p = max(open_p, close_p) * (1.0 + abs(random.gauss(0, volatility * 0.5)))
        low_p = min(open_p, close_p) * (1.0 - abs(random.gauss(0, volatility * 0.5)))
        volume = abs(random.gauss(100.0, 35.0)) * (1.0 + abs(shock) * 100)

        current_price = close_p
        ts = base_time + timedelta(minutes=i * timeframe_minutes)

        bars.append(
            Bar(
                symbol=symbol,
                timestamp=ts,
                open=Decimal(str(round(open_p, 4))),
                high=Decimal(str(round(high_p, 4))),
                low=Decimal(str(round(low_p, 4))),
                close=Decimal(str(round(close_p, 4))),
                volume=Decimal(str(round(volume, 2))),
                trades_count=int(volume * 1.5),
            )
        )
    return bars
