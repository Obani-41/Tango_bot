"""
High-Frequency Order Book Imbalance (OBI) & Micro-Price Scalper.
Operates on L2 book depth to exploit sub-second liquidity pressure and queue imbalances.
"""

from __future__ import annotations
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import OrderBook, Tick, Bar, Signal, Fill
from tango.strategies.base import Strategy
from tango.core.fast_core import FastAntiSpoofFlickerFilter, FastIcebergDetector


class OBIMicroPriceScalper(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_obi_scalper",
        display_name: str = "OBI Micro-Price Ultra-Scalper",
        symbols: Optional[List[str]] = None,
        imbalance_threshold: float = 0.35,  # Trigger threshold +/- 0.35
        depth_levels: int = 5,
        base_quantity: Decimal = Decimal("0.05"),
        cooldown_seconds: float = 2.0,
        randomize_order_footprint: bool = False,
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        params = {
            "imbalance_threshold": imbalance_threshold,
            "depth_levels": depth_levels,
            "base_quantity": str(base_quantity),
            "cooldown_seconds": cooldown_seconds,
            "randomize_order_footprint": randomize_order_footprint,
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
        self.imbalance_threshold = Decimal(str(imbalance_threshold))
        self.depth_levels = depth_levels
        self.base_quantity = base_quantity
        self.cooldown_seconds = cooldown_seconds
        self.randomize_order_footprint = randomize_order_footprint
        self._last_signal_time: Dict[str, float] = {}
        # Adversarial Microstructure Defenses
        self._flicker_filter = FastAntiSpoofFlickerFilter(min_persist_ms=2.0)
        self._iceberg_detector = FastIcebergDetector(threshold_multiplier=1.5)

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        sym = book.symbol
        now = time.monotonic()
        if now - self._last_signal_time.get(sym, 0.0) < self.cooldown_seconds:
            return None

        obi = book.order_book_imbalance(depth=self.depth_levels)
        micro_p = book.micro_price()
        mid_p = book.mid_price

        if not micro_p or not mid_p or not book.best_bid or not book.best_ask:
            return None

        # Check for hidden iceberg resistance wall
        ask_iceberg = self._iceberg_detector.check_level(float(book.best_ask))
        bid_iceberg = self._iceberg_detector.check_level(float(book.best_bid))

        price_delta = micro_p - mid_p
        confidence = float(min(Decimal("0.99"), Decimal("0.5") + abs(obi) / Decimal("2")))

        # Dither child order size if anti-fingerprinting footprint randomization is enabled
        if self.randomize_order_footprint:
            order_qty = Decimal(str(self.dither_child_order_size(float(self.base_quantity), min_pct=-0.035, max_pct=0.035, lot_size=0.001)))
        else:
            order_qty = self.base_quantity

        # Extreme Bid Imbalance: aggressive buyer pressure pushing through asks (if no massive ask iceberg blocking)
        if obi >= self.imbalance_threshold and price_delta > Decimal("0") and not ask_iceberg["has_iceberg"]:
            self._last_signal_time[sym] = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.LONG,
                desired_quantity=order_qty,
                confidence=confidence,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"obi": float(obi), "micro_price": float(micro_p), "trigger": "BID_IMBALANCE"},
            )

        # Extreme Ask Imbalance: aggressive seller pressure pushing down bids (if no massive bid iceberg absorbing)
        elif obi <= -self.imbalance_threshold and price_delta < Decimal("0") and not bid_iceberg["has_iceberg"]:
            self._last_signal_time[sym] = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.SHORT,
                desired_quantity=order_qty,
                confidence=confidence,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"obi": float(obi), "micro_price": float(micro_p), "trigger": "ASK_IMBALANCE"},
            )

        return None

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        if not self._is_active or bar.symbol not in self.symbols:
            return None
        # Derive bar-level order flow pressure proxy
        spread = bar.range * Decimal("0.1")
        if bar.is_bullish and bar.range > 0:
            vol_ratio = (bar.close - bar.open) / bar.range
            if vol_ratio > Decimal("0.6"):
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=bar.symbol,
                    side=OrderSide.LONG,
                    desired_quantity=self.base_quantity,
                    confidence=0.85,
                    exchange=self.preferred_exchange,
                    order_type=OrderType.MARKET,
                    limit_price=bar.close,
                    metadata={"proxy_obi": float(vol_ratio), "trigger": "BAR_BULLISH_IMBALANCE"},
                )
        elif not bar.is_bullish and bar.range > 0:
            vol_ratio = (bar.open - bar.close) / bar.range
            if vol_ratio > Decimal("0.6"):
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=bar.symbol,
                    side=OrderSide.SHORT,
                    desired_quantity=self.base_quantity,
                    confidence=0.85,
                    exchange=self.preferred_exchange,
                    order_type=OrderType.MARKET,
                    limit_price=bar.close,
                    metadata={"proxy_obi": float(vol_ratio), "trigger": "BAR_BEARISH_IMBALANCE"},
                )
        return None
