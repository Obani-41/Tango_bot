"""
Strategy Abstract Base Class for Tango Scalping Framework.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from tango.core.enums import StrategyArchetype, ExchangeId, LifecycleState
from tango.core.models import Bar, Tick, OrderBook, Signal, Fill
from tango.core.fast_core import FastThreadLocalStrategyPrng, randomize_child_order_size


class Strategy(ABC):
    def __init__(
        self,
        strategy_id: str,
        display_name: str,
        archetype: StrategyArchetype,
        symbols: List[str],
        timeframe: str = "1m",
        params: Optional[Dict[str, Any]] = None,
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        self.strategy_id = strategy_id
        self.display_name = display_name
        self.archetype = archetype
        self.symbols = symbols
        self.timeframe = timeframe
        self.params = params or {}
        self.preferred_exchange = preferred_exchange
        self.lifecycle_state = LifecycleState.WARMING_UP
        self._is_active: bool = False
        # Deterministic, thread-local PRNG for microsecond quote dithering isolated from global random state
        seed = (hash(strategy_id) & 0xFFFFFFFF) or 0x8F4A21
        self._prng = FastThreadLocalStrategyPrng(seed=seed)

    def generate_quote_dither_us(self, min_us: int = 15, max_us: int = 85) -> int:
        """Generates isolated microsecond order jitter (15 - 85 us) avoiding global PRNG lock contention."""
        return self._prng.generate_dither_us(min_us, max_us)

    def dither_child_order_size(
        self,
        base_qty: float,
        min_pct: float = -0.035,
        max_pct: float = 0.035,
        lot_size: float = 0.0001
    ) -> float:
        """Randomizes child order size within subtle bounds (e.g. 0.483 vs 0.500) to defeat predatory HFT fingerprinting."""
        seed = self._prng.generate_dither_us()
        return randomize_child_order_size(base_qty, min_pct, max_pct, lot_size, seed=seed)

    def on_start(self) -> None:
        self._is_active = True

    def on_stop(self) -> None:
        self._is_active = False

    @abstractmethod
    def on_tick(self, tick: Tick) -> Optional[Signal]:
        """Sub-second event handler for tick-level scalping."""
        pass

    @abstractmethod
    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        """L2 depth event handler for micro-price and imbalance scalping."""
        pass

    @abstractmethod
    def on_bar(self, bar: Bar) -> Optional[Signal]:
        """Completed candle event handler."""
        pass

    def on_fill(self, fill: Fill) -> None:
        """Called whenever an order submitted by this strategy fills."""
        pass

    def get_state(self) -> Dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "display_name": self.display_name,
            "archetype": self.archetype.value,
            "symbols": self.symbols,
            "timeframe": self.timeframe,
            "is_active": self._is_active,
            "lifecycle_state": self.lifecycle_state.value,
            "params": self.params,
        }
