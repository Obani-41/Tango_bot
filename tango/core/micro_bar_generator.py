"""
Tango Quantitative Trading Engine - Micro-Bar Generator & Vectorized Rolling Buffer
Borrowed and modernized from VNPY (VeighNa) BarGenerator & ArrayManager.
Synthesizes real-time sub-second ticks into 1-second and 1-minute OHLCV candlestick bars
with zero-allocation rolling NumPy arrays for instant technical indicator computation.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, List, Optional
import numpy as np


@dataclass(slots=True)
class MicroBar:
    """Standardized OHLCV candlestick bar produced by MicroBarGenerator."""
    symbol: str
    timestamp: datetime
    interval_seconds: int
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: Decimal
    trade_count: int = 1


class RollingBarBuffer:
    """
    Fixed-size circular buffer maintaining rolling NumPy arrays of OHLCV bars.
    Provides sub-microsecond vectorized technical analysis indicator calculations.
    """

    def __init__(self, size: int = 100):
        self.size = size
        self.count = 0
        self.inited = False

        self.open_array = np.zeros(size, dtype=np.float64)
        self.high_array = np.zeros(size, dtype=np.float64)
        self.low_array = np.zeros(size, dtype=np.float64)
        self.close_array = np.zeros(size, dtype=np.float64)
        self.volume_array = np.zeros(size, dtype=np.float64)

    def update_bar(self, bar: MicroBar) -> None:
        """Pushes a completed bar into the rolling buffer."""
        self.count += 1
        if not self.inited and self.count >= self.size:
            self.inited = True

        # Shift elements left (FIFO circular roll)
        self.open_array[:-1] = self.open_array[1:]
        self.high_array[:-1] = self.high_array[1:]
        self.low_array[:-1] = self.low_array[1:]
        self.close_array[:-1] = self.close_array[1:]
        self.volume_array[:-1] = self.volume_array[1:]

        # Insert new values at tail
        self.open_array[-1] = float(bar.open_price)
        self.high_array[-1] = float(bar.high_price)
        self.low_array[-1] = float(bar.low_price)
        self.close_array[-1] = float(bar.close_price)
        self.volume_array[-1] = float(bar.volume)

    def sma(self, period: int = 20) -> float:
        """Fast vectorized Simple Moving Average."""
        if self.count < period:
            return float(self.close_array[-1])
        return float(np.mean(self.close_array[-period:]))

    def vwap(self, period: int = 20) -> float:
        """Fast Volume-Weighted Average Price."""
        p = min(period, self.count) if self.count > 0 else 1
        pv = self.close_array[-p:] * self.volume_array[-p:]
        vol_sum = np.sum(self.volume_array[-p:])
        if vol_sum <= 0:
            return float(self.close_array[-1])
        return float(np.sum(pv) / vol_sum)

    def bollinger_bands(self, period: int = 20, num_std: float = 2.0) -> tuple[float, float, float]:
        """Returns (mid, upper, lower) Bollinger Bands."""
        p = min(period, self.count) if self.count > 0 else 1
        closes = self.close_array[-p:]
        mid = float(np.mean(closes))
        std = float(np.std(closes))
        upper = mid + (num_std * std)
        lower = mid - (num_std * std)
        return mid, upper, lower

    def atr(self, period: int = 14) -> float:
        """Average True Range."""
        p = min(period, self.count) if self.count > 1 else 1
        highs = self.high_array[-p:]
        lows = self.low_array[-p:]
        tr = highs - lows
        return float(np.mean(tr))


class MicroBarGenerator:
    """
    Synthesizes streaming sub-second ticks into discrete 1-second or 1-minute OHLCV bars.
    Invokes on_bar callback immediately when a bar window completes.
    """

    def __init__(
        self,
        symbol: str,
        interval_seconds: int = 1,
        on_bar_callback: Optional[Callable[[MicroBar], None]] = None,
    ):
        self.symbol = symbol
        self.interval_seconds = interval_seconds
        self.on_bar_callback = on_bar_callback

        self.current_bar: Optional[MicroBar] = None
        self.buffer = RollingBarBuffer(size=100)

    def update_tick(self, price: Decimal, volume: Decimal, timestamp: datetime) -> Optional[MicroBar]:
        """
        Updates current bar with a newly arrived tick.
        Emits completed MicroBar when the tick crosses the time boundary.
        """
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)

        completed_bar: Optional[MicroBar] = None

        if self.current_bar is None:
            self._start_new_bar(price, volume, timestamp)
        else:
            time_delta = (timestamp - self.current_bar.timestamp).total_seconds()
            if time_delta >= self.interval_seconds:
                # Bar window has ended: push completed bar
                completed_bar = self.current_bar
                self.buffer.update_bar(completed_bar)
                if self.on_bar_callback:
                    self.on_bar_callback(completed_bar)

                # Start fresh bar
                self._start_new_bar(price, volume, timestamp)
            else:
                # In-window tick update
                bar = self.current_bar
                if price > bar.high_price:
                    bar.high_price = price
                if price < bar.low_price:
                    bar.low_price = price
                bar.close_price = price
                bar.volume += volume
                bar.trade_count += 1

        return completed_bar

    def _start_new_bar(self, price: Decimal, volume: Decimal, timestamp: datetime) -> None:
        self.current_bar = MicroBar(
            symbol=self.symbol,
            timestamp=timestamp,
            interval_seconds=self.interval_seconds,
            open_price=price,
            high_price=price,
            low_price=price,
            close_price=price,
            volume=volume,
            trade_count=1,
        )
