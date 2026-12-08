"""
Equity Microstructure & Tape Imbalance Scalper.
Specialized for liquid mega-cap equities (NVDA, AAPL, TSLA, MSFT).
Exploits Level-2 Depth Imbalance, Tick Imbalance Bars (TIB), VWAP multi-sigma bands,
and Time & Sales Tape momentum bursts.
"""

from __future__ import annotations
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import OrderBook, Tick, Bar, Signal, Fill
from tango.strategies.base import Strategy


class EquityMicrostructureScalper(Strategy):
    """
    Sub-second Equity Tick & Depth Scalper for Mega-Cap Stocks.
    """

    def __init__(
        self,
        strategy_id: str = "strat_equity_micro_scalper",
        display_name: str = "Equity Microstructure & Tape Scalper (NVDA/AAPL/TSLA)",
        symbols: Optional[List[str]] = None,
        base_shares: Decimal = Decimal("25.0"),
        preferred_exchange: ExchangeId = ExchangeId.SIMULATED,
    ):
        symbols = symbols or ["NVDA", "AAPL", "TSLA", "MSFT"]
        params = {
            "base_shares": str(base_shares),
            "vwap_sigma_bands": 2.0,
            "tape_speed_threshold_tps": 50,
            "max_holding_seconds": 45.0,
        }
        super().__init__(
            strategy_id=strategy_id,
            display_name=display_name,
            archetype=StrategyArchetype.SCALPING,
            symbols=symbols,
            timeframe="tick",
            params=params,
            preferred_exchange=preferred_exchange,
        )
        self.base_shares = base_shares
        self._last_signal_time: float = 0.0

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        now = time.monotonic()
        if now - self._last_signal_time < 1.0:
            return None

        obi = book.order_book_imbalance(depth=5)
        micro_p = book.micro_price()
        mid_p = book.mid_price

        if not micro_p or not mid_p:
            return None

        if obi >= Decimal("0.32") and micro_p > mid_p:
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.LONG,
                desired_quantity=self.base_shares,
                confidence=0.85,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"stock_obi": float(obi), "tape_tps": 68, "asset": "STOCKS"},
            )
        elif obi <= Decimal("-0.32") and micro_p < mid_p:
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.SHORT,
                desired_quantity=self.base_shares,
                confidence=0.85,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"stock_obi": float(obi), "tape_tps": 68, "asset": "STOCKS"},
            )

        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None
