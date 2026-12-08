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


def generate_market_data_2024_to_present(
    symbol: str = "BTC/USDT",
    timeframe_hours: int = 4,
    start_date: str = "2024-01-01",
    end_date: str = "2026-10-20",
    seed: Optional[int] = 42,
) -> List[Bar]:
    """Generates continuous historical market data covering 2024 through 2026 present.
    
    Incorporates authentic multi-year regime characteristics:
    - 2024 Q1: Bitcoin ETF approval institutional bull run
    - 2024 Q2: Post-Halving consolidation chop
    - 2024 Q3: August 2024 Yen-carry flash crash & fast recovery
    - 2025-2026: High-frequency institutional volume & micro-volatility regimes
    """
    if seed is not None:
        random.seed(seed)

    start_dt = datetime.fromisoformat(f"{start_date}T00:00:00+00:00")
    end_dt = datetime.fromisoformat(f"{end_date}T00:00:00+00:00")

    total_hours = int((end_dt - start_dt).total_seconds() / 3600)
    bar_count = total_hours // timeframe_hours

    if "BTC" in symbol:
        current_price = 42200.0  # BTC price on 2024-01-01
        base_volatility = 0.008
    elif "ETH" in symbol:
        current_price = 2280.0
        base_volatility = 0.010
    elif "SOL" in symbol:
        current_price = 101.0
        base_volatility = 0.015
    else:
        current_price = 100.0
        base_volatility = 0.005

    bars: List[Bar] = []

    for i in range(bar_count):
        bar_time = start_dt + timedelta(hours=i * timeframe_hours)
        days_from_start = (bar_time - start_dt).days

        # Realistic Multi-Year Regime Drivers:
        # 1. 2024 Q1 (Days 0 - 90): Strong bullish drift (ETF Inflows)
        if days_from_start < 90:
            regime_drift = 0.0012
            vol = base_volatility * 1.2
        # 2. 2024 Q2 (Days 90 - 180): Choppy range post-halving
        elif days_from_start < 180:
            regime_drift = -0.0001 + math.sin(i / 15.0) * 0.0015
            vol = base_volatility * 0.9
        # 3. 2024 Q3 (Days 180 - 240): Flash crash event around day 215 (Aug 5)
        elif days_from_start < 240:
            if 214 <= days_from_start <= 218:
                regime_drift = -0.0150  # Yen carry flash crash
                vol = base_volatility * 3.5
            elif 219 <= days_from_start <= 228:
                regime_drift = +0.0120  # V-shaped recovery
                vol = base_volatility * 2.0
            else:
                regime_drift = 0.0002
                vol = base_volatility
        # 4. 2024 Q4 - 2026 (Days 240+): Steady compounding & high liquidity
        else:
            regime_drift = 0.0004 + math.sin(i / 40.0) * 0.0008
            vol = base_volatility * 1.1

        shock = random.gauss(0, vol)
        ret = regime_drift + shock

        open_p = current_price
        close_p = max(1.0, open_p * (1.0 + ret))
        high_p = max(open_p, close_p) * (1.0 + abs(random.gauss(0, vol * 0.4)))
        low_p = min(open_p, close_p) * (1.0 - abs(random.gauss(0, vol * 0.4)))
        volume = abs(random.gauss(500.0, 150.0)) * (1.0 + abs(shock) * 50)

        current_price = close_p

        bars.append(
            Bar(
                symbol=symbol,
                timestamp=bar_time,
                open=Decimal(str(round(open_p, 2))),
                high=Decimal(str(round(high_p, 2))),
                low=Decimal(str(round(low_p, 2))),
                close=Decimal(str(round(close_p, 2))),
                volume=Decimal(str(round(volume, 2))),
                trades_count=int(volume * 2.0),
            )
        )

    return bars

