"""
Tango Quantitative Trading Engine - Packet Batching Pipeline
Borrowed and modernized from Roq Trading Solutions (Event<BatchBegin> & Event<BatchEnd>).
Buffers high-frequency tick bursts arriving in a single network frame and evaluates
strategy logic once per batch, slashing CPU overhead during market volatility spikes.
"""

from __future__ import annotations
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable, List, Optional, Tuple


@dataclass(frozen=True, slots=True)
class BufferedTick:
    symbol: str
    price: Decimal
    volume: Decimal
    timestamp_ns: int


class BatchDebouncePipeline:
    """
    Groups microsecond market data updates arriving in the same network burst.
    Prevents redundant intermediate strategy evaluations, ensuring the bot only acts
    on the final consolidated state of the order book.
    """

    def __init__(self, strategy_callback: Optional[Callable[[str, Decimal, Decimal], None]] = None):
        self.strategy_callback = strategy_callback
        self.in_batch: bool = False
        self._buffered_ticks: List[BufferedTick] = []
        self._total_batches_processed: int = 0
        self._total_ticks_debounced: int = 0

    def batch_begin(self) -> None:
        """Marks the start of a network burst (e.g. WebSocket frame packet)."""
        self.in_batch = True
        self._buffered_ticks.clear()

    def update_tick(self, symbol: str, price: Decimal, volume: Decimal) -> None:
        """Ingests a tick update. If inside a batch, buffers it without firing callback."""
        now_ns = time.perf_counter_ns()
        tick = BufferedTick(symbol=symbol, price=price, volume=volume, timestamp_ns=now_ns)

        if self.in_batch:
            self._buffered_ticks.append(tick)
        else:
            # Not in batch mode: dispatch immediately
            if self.strategy_callback:
                self.strategy_callback(symbol, price, volume)

    def batch_end(self) -> Optional[BufferedTick]:
        """
        Marks the end of a network burst.
        Dispatches the strategy callback once using the latest consolidated tick.
        """
        self.in_batch = False
        self._total_batches_processed += 1

        if not self._buffered_ticks:
            return None

        # Take the most recent tick in the burst
        latest_tick = self._buffered_ticks[-1]
        ticks_in_burst = len(self._buffered_ticks)
        self._total_ticks_debounced += (ticks_in_burst - 1)

        if self.strategy_callback:
            self.strategy_callback(latest_tick.symbol, latest_tick.price, latest_tick.volume)

        self._buffered_ticks.clear()
        return latest_tick

    @property
    def total_batches(self) -> int:
        return self._total_batches_processed

    @property
    def debounced_ticks_count(self) -> int:
        return self._total_ticks_debounced

    @property
    def burst_efficiency_ratio(self) -> Decimal:
        """Ratio of redundant ticks eliminated (0.0 to 1.0)."""
        total = self._total_batches_processed + self._total_ticks_debounced
        if total == 0:
            return Decimal("0.0")
        return Decimal(str(self._total_ticks_debounced)) / Decimal(str(total))
