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
    async def cancel_all_orders(self, symbol: Optional[str] = None) -> int:
        """Cancels all resting orders (optionally for a symbol). Returns count of canceled orders."""
        pass

    @abstractmethod
    async def flatten_positions(self, symbol: Optional[str] = None) -> List[Order]:
        """Liquidates open inventory to zero via aggressive market orders."""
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

    def parse_response_headers(self, headers: Any, status_code: int = 200) -> Dict[str, Any]:
        """Parses exchange response headers on EVERY response and applies proactive 80% throttling."""
        from tango.core.fast_core import fast_ratelimit_parse_headers
        if isinstance(headers, dict):
            raw_text = "\r\n".join(f"{k}: {v}" for k, v in headers.items()) + "\r\n"
        else:
            raw_text = str(headers)
        return fast_ratelimit_parse_headers(raw_text, status_code)

    def classify_order_rejection(self, error_code: int, error_msg: Optional[str] = None) -> Dict[str, Any]:
        """Classifies exchange error code into TRANSIENT_RETRYABLE, LOGIC_MICROSTRUCTURE, FATAL_ACCOUNT_FREEZE."""
        from tango.core.fast_core import fast_order_reject_classify
        return fast_order_reject_classify(error_code, error_msg)

    @staticmethod
    def format_price_aligned(price: float, tick_size: float) -> str:
        """Enforces modular tick alignment and eliminates invalid trailing zeros / scientific notation."""
        from tango.core.fast_core import fast_numeric_format_aligned
        return fast_numeric_format_aligned(price, tick_size)

    @staticmethod
    def format_qty_aligned(qty: float, step_size: float) -> str:
        """Enforces modular step alignment and eliminates invalid trailing zeros."""
        from tango.core.fast_core import fast_numeric_format_aligned
        return fast_numeric_format_aligned(qty, step_size)
