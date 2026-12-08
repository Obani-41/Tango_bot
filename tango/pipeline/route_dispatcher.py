"""Tango Pipeline: Fast State-Store Route Dispatcher.

Inspired by jesse-ai/jesse (jesse/routes.py and jesse/store).
Provides a centralized, zero-copy in-memory state store and declarative route dispatcher
for multi-symbol, multi-strategy micro-capital execution. Eliminates redundant order book
parsing and decouples strategy logic from exchange data feeds.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


@dataclass
class RouteConfig:
    """A single declarative strategy route."""
    route_id: str
    exchange: str  # e.g. "binance", "deriv"
    symbol: str  # e.g. "BTC/USDT", "R_75"
    timeframe: str  # e.g. "tick", "1m", "5m"
    strategy_name: str
    allocation_weight: float  # Fraction of capital (e.g. 0.50 for 50%)
    enabled: bool = True
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TickerState:
    """Zero-copy in-memory state for a single trading pair."""
    exchange: str
    symbol: str
    best_bid: float = 0.0
    best_ask: float = 0.0
    bid_qty: float = 0.0
    ask_qty: float = 0.0
    last_price: float = 0.0
    last_qty: float = 0.0
    volume_24h: float = 0.0
    updated_at_ns: int = 0

    @property
    def mid_price(self) -> float:
        if self.best_bid > 0 and self.best_ask > 0:
            return (self.best_bid + self.best_ask) / 2.0
        return self.last_price

    @property
    def spread_bps(self) -> float:
        mid = self.mid_price
        if mid > 0:
            return ((self.best_ask - self.best_bid) / mid) * 10000.0
        return 0.0


class StateStore:
    """Centralized high-speed in-memory state store for tickers, books, and open positions."""

    def __init__(self) -> None:
        self._tickers: Dict[Tuple[str, str], TickerState] = {}
        self._positions: Dict[Tuple[str, str], float] = {}

    def get_or_create_ticker(self, exchange: str, symbol: str) -> TickerState:
        key = (exchange.lower(), symbol.upper())
        if key not in self._tickers:
            self._tickers[key] = TickerState(exchange=exchange.lower(), symbol=symbol.upper())
        return self._tickers[key]

    def update_book(
        self,
        exchange: str,
        symbol: str,
        best_bid: float,
        best_ask: float,
        bid_qty: float,
        ask_qty: float,
        timestamp_ns: Optional[int] = None,
    ) -> TickerState:
        ticker = self.get_or_create_ticker(exchange, symbol)
        ticker.best_bid = best_bid
        ticker.best_ask = best_ask
        ticker.bid_qty = bid_qty
        ticker.ask_qty = ask_qty
        ticker.updated_at_ns = timestamp_ns or time.time_ns()
        return ticker

    def update_trade(
        self,
        exchange: str,
        symbol: str,
        last_price: float,
        last_qty: float,
        timestamp_ns: Optional[int] = None,
    ) -> TickerState:
        ticker = self.get_or_create_ticker(exchange, symbol)
        ticker.last_price = last_price
        ticker.last_qty = last_qty
        ticker.updated_at_ns = timestamp_ns or time.time_ns()
        return ticker

    def get_position(self, exchange: str, symbol: str) -> float:
        return self._positions.get((exchange.lower(), symbol.upper()), 0.0)

    def set_position(self, exchange: str, symbol: str, quantity: float) -> None:
        self._positions[(exchange.lower(), symbol.upper())] = quantity


class RouteDispatcher:
    """Routes shared market data updates to registered strategies with micro-capital sizing validation."""

    def __init__(self, state_store: Optional[StateStore] = None, account_balance: float = 30.0) -> None:
        self.state_store = state_store or StateStore()
        self.account_balance = account_balance
        self._routes: Dict[str, RouteConfig] = {}
        self._listeners: Dict[str, List[Callable[[TickerState, RouteConfig], None]]] = {}

    def register_route(
        self,
        route_id: str,
        exchange: str,
        symbol: str,
        timeframe: str,
        strategy_name: str,
        allocation_weight: float,
        listener: Optional[Callable[[TickerState, RouteConfig], None]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> RouteConfig:
        """Register a new strategy execution route."""
        config = RouteConfig(
            route_id=route_id,
            exchange=exchange.lower(),
            symbol=symbol.upper(),
            timeframe=timeframe,
            strategy_name=strategy_name,
            allocation_weight=max(0.0, min(1.0, allocation_weight)),
            params=params or {},
        )
        self._routes[route_id] = config
        if listener:
            if route_id not in self._listeners:
                self._listeners[route_id] = []
            self._listeners[route_id].append(listener)
        return config

    def validate_allocations(self) -> Tuple[bool, str]:
        """Verify that total allocation weights do not exceed 100% and satisfy min notional."""
        active_routes = [r for r in self._routes.values() if r.enabled]
        total_weight = sum(r.allocation_weight for r in active_routes)
        if total_weight > 1.0001:
            return False, f"Total allocation weight ({total_weight:.2f}) exceeds 1.0 (100%)"

        for r in active_routes:
            allocated_usd = self.account_balance * r.allocation_weight
            # Binance spot min notional rule ($5.00)
            if r.exchange == "binance" and 0 < allocated_usd < 5.0:
                return (
                    False,
                    f"Route {r.route_id} allocated ${allocated_usd:.2f}, below exchange min notional $5.00",
                )

        return True, "Allocations valid"

    def dispatch_tick(
        self,
        exchange: str,
        symbol: str,
        best_bid: float,
        best_ask: float,
        bid_qty: float,
        ask_qty: float,
        last_price: Optional[float] = None,
    ) -> int:
        """Dispatch a book tick to all active routes subscribed to this (exchange, symbol).
        
        Returns the number of route callbacks invoked.
        """
        ticker = self.state_store.update_book(
            exchange=exchange,
            symbol=symbol,
            best_bid=best_bid,
            best_ask=best_ask,
            bid_qty=bid_qty,
            ask_qty=ask_qty,
        )
        if last_price is not None:
            ticker.last_price = last_price

        invoked = 0
        ex_lower = exchange.lower()
        sym_upper = symbol.upper()

        for route in self._routes.values():
            if route.enabled and route.exchange == ex_lower and route.symbol == sym_upper:
                callbacks = self._listeners.get(route.route_id, [])
                for cb in callbacks:
                    try:
                        cb(ticker, route)
                        invoked += 1
                    except Exception:
                        pass
        return invoked

    def get_routes(self) -> List[RouteConfig]:
        return list(self._routes.values())
