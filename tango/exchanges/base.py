"""
Base Protocol & Abstract Base Class for Exchange Adapters.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import ExchangeId
from tango.core.models import Order, Fill, Position, OrderBook, Tick
from tango.exchanges.rate_limiter import ExchangeRateLimiter


class ExchangeAdapter(ABC):
    def __init__(self, exchange_id: ExchangeId, testnet: bool = True):
        self.exchange_id = exchange_id
        self.testnet = testnet
        self._is_connected: bool = False
        self._latency_ms: float = 0.0
        self.rate_limiter = ExchangeRateLimiter(exchange_id=exchange_id.value)

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    @property
    def latency_ms(self) -> float:
        return round(self._latency_ms, 2)

    @abstractmethod
    async def connect(self) -> bool:
        """Authenticates and establishes WebSocket / REST sessions."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Gracefully cancels unprotective orders and closes connections."""
        pass

    @abstractmethod
    async def submit_order(self, order: Order) -> Order:
        """Sends order to exchange with rate-limiting and anti-fingerprinting."""
        pass

    @abstractmethod
    async def cancel_order(self, client_order_id: str, symbol: str) -> bool:
        """Cancels open order."""
        pass

    @abstractmethod
    async def get_balances(self) -> Dict[str, Decimal]:
        """Returns map of asset symbol -> free balance."""
        pass

    @abstractmethod
    async def get_positions(self) -> List[Position]:
        """Fetches active positions directly from exchange truth."""
        pass

    @abstractmethod
    async def fetch_order_book(self, symbol: str, depth: int = 20) -> OrderBook:
        """Fetches current L2 order book snapshot."""
        pass

    @abstractmethod
    async def reconcile(self) -> Dict[str, Any]:
        """Audits exchange positions against local state to prevent phantom fills."""
        pass
