"""
Strategy Abstract Base Class for Tango Scalping Framework.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from tango.core.enums import StrategyArchetype, ExchangeId, LifecycleState
from tango.core.models import Bar, Tick, OrderBook, Signal, Fill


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
