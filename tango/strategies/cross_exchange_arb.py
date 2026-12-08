"""
Cross-Exchange Spread & Latency Arbitrage Scalper.
Monitors price disparities across Binance and Kraken to exploit brief market mispricings.
Uses C++ accelerated net spread calculations with fee deductions.
"""

from __future__ import annotations
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any, Tuple

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import OrderBook, Tick, Bar, Signal
from tango.strategies.base import Strategy
from tango.core.fast_core import calc_cross_arbitrage_spread


class CrossExchangeArbScalper(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_cross_arb_scalper",
        display_name: str = "Cross-Exchange Latency & Spread Arbitrage (Binance vs Kraken)",
        symbols: Optional[List[str]] = None,
        min_net_spread_bps: float = 8.0,  # Minimum 8 bps profit after dual exchange fees
        base_quantity: Decimal = Decimal("0.05"),
    ):
        symbols = symbols or ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        params = {
            "min_net_spread_bps": min_net_spread_bps,
            "base_quantity": str(base_quantity),
        }
        super().__init__(
            strategy_id=strategy_id,
            display_name=display_name,
            archetype=StrategyArchetype.ARBITRAGE,
            symbols=symbols,
            timeframe="tick",
            params=params,
            preferred_exchange=ExchangeId.BINANCE,
        )
        self.min_spread_bps = Decimal(str(min_net_spread_bps))
        self.base_quantity = base_quantity
        self._latest_books: Dict[Tuple[str, ExchangeId], OrderBook] = {}

    def update_book(self, book: OrderBook) -> Optional[Signal]:
        key = (book.symbol, book.exchange)
        self._latest_books[key] = book

        sym = book.symbol
        binance_book = self._latest_books.get((sym, ExchangeId.BINANCE))
        kraken_book = self._latest_books.get((sym, ExchangeId.KRAKEN))

        if (binance_book and kraken_book and 
            binance_book.best_bid and binance_book.best_ask and 
            kraken_book.best_bid and kraken_book.best_ask):

            b_bid = float(binance_book.best_bid)
            b_ask = float(binance_book.best_ask)
            k_bid = float(kraken_book.best_bid)
            k_ask = float(kraken_book.best_ask)

            # Case 1: Binance Bid > Kraken Ask (Sell Binance, Buy Kraken)
            net_bps1 = calc_cross_arbitrage_spread(b_bid, k_ask, fee_a_bps=2.5, fee_b_bps=2.5)
            if net_bps1 >= float(self.min_spread_bps):
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.LONG,
                    desired_quantity=self.base_quantity,
                    confidence=0.97,
                    exchange=ExchangeId.KRAKEN,
                    order_type=OrderType.MARKET,
                    limit_price=kraken_book.best_ask,
                    metadata={"target_exchange": "binance", "net_spread_bps": round(net_bps1, 2), "action": "BUY_KRAKEN_SELL_BINANCE"},
                )

            # Case 2: Kraken Bid > Binance Ask (Buy Binance, Sell Kraken)
            net_bps2 = calc_cross_arbitrage_spread(k_bid, b_ask, fee_a_bps=2.5, fee_b_bps=2.5)
            if net_bps2 >= float(self.min_spread_bps):
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.LONG,
                    desired_quantity=self.base_quantity,
                    confidence=0.97,
                    exchange=ExchangeId.BINANCE,
                    order_type=OrderType.MARKET,
                    limit_price=binance_book.best_ask,
                    metadata={"target_exchange": "kraken", "net_spread_bps": round(net_bps2, 2), "action": "BUY_BINANCE_SELL_KRAKEN"},
                )

        return None

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return self.update_book(book)

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None
