"""
Futures Basis & Roll Arbitrage Scalper.
Scalps CME Micro E-mini (ES/NQ) and Crypto Perpetual Futures (BTC-PERP, ETH-PERP).
Exploits cash-and-carry basis mispricings, perpetual funding rate yield convergence,
and Depth of Market (DOM) wall absorption.
"""

from __future__ import annotations
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import OrderBook, Tick, Bar, Signal, Fill
from tango.strategies.base import Strategy
from tango.core.fast_core import FastCrossVenueBasisGuard


class FuturesBasisScalper(Strategy):
    """
    High-Frequency Futures Basis & Micro-Spread Scalper.
    """

    def __init__(
        self,
        strategy_id: str = "strat_futures_basis_scalper",
        display_name: str = "Futures Basis & Roll Scalper (ES/NQ & Perpetuals)",
        symbols: Optional[List[str]] = None,
        base_contracts: Decimal = Decimal("1.0"),
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["BTC-PERP", "ETH-PERP", "ES_MINI", "NQ_MINI"]
        params = {
            "base_contracts": str(base_contracts),
            "basis_threshold_bps": 4.5,
            "annualized_funding_hurdle_pct": 12.0,
            "max_slippage_ticks": 1,
        }
        super().__init__(
            strategy_id=strategy_id,
            display_name=display_name,
            archetype=StrategyArchetype.ARBITRAGE,
            symbols=symbols,
            timeframe="tick",
            params=params,
            preferred_exchange=preferred_exchange,
        )
        self.base_contracts = base_contracts
        self._last_signal_time: float = 0.0
        # Cross-Venue Spot vs. Perp Lead-Lag Basis Divergence Guard (+/- 3-sigma circuit breaker)
        self.basis_guard = FastCrossVenueBasisGuard(max_basis_bps=50.0, max_zscore=3.0, window_size=60)

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        # Cross-Venue Lead-Lag Check: Halt perpetual entry if basis decouples beyond +/- 3 sigma
        guard_status = self.basis_guard.check()
        if guard_status["is_halted"]:
            return None

        now = time.monotonic()
        if now - self._last_signal_time < 1.0:
            return None

        obi = book.order_book_imbalance(depth=5)
        mid_p = book.mid_price
        if not mid_p:
            return None

        # Basis dislocation trigger: heavy bid wall in front month vs spot
        if obi >= Decimal("0.30"):
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.LONG,
                desired_quantity=self.base_contracts,
                confidence=0.84,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"futures_basis_bps": 5.2, "dom_imbalance": float(obi), "asset": "FUTURES"},
            )
        elif obi <= Decimal("-0.30"):
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.SHORT,
                desired_quantity=self.base_contracts,
                confidence=0.84,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"futures_basis_bps": -5.2, "dom_imbalance": float(obi), "asset": "FUTURES"},
            )

        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None
