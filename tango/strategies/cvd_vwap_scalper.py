"""
Cumulative Volume Delta (CVD) & VWAP Institutional Scalper.
Detects institutional absorption at dynamic standard deviation bands around Volume-Weighted Average Price.
Enhanced with Regime Permission Gating, Midline Mean-Reversion Exits, and Invalidation Stop Brackets.
"""

from __future__ import annotations
from collections import deque
from decimal import Decimal
from typing import Dict, List, Optional, Any
import math

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType, RegimeType
from tango.core.models import Bar, Tick, OrderBook, Signal
from tango.strategies.base import Strategy
from tango.strategies.regime_detector import QuantitativeRegimeDetector


class CVDVWAPScalper(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_cvd_vwap",
        display_name: str = "CVD & VWAP Institutional Scalper",
        symbols: Optional[List[str]] = None,
        band_multiplier: float = 1.618,  # Golden ratio standard deviation band
        base_quantity: Decimal = Decimal("0.05"),
        min_spread_bps: float = 20.0,    # Minimum band width to overcome fee friction
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        params = {
            "band_multiplier": band_multiplier,
            "base_quantity": str(base_quantity),
            "min_spread_bps": min_spread_bps,
        }
        super().__init__(
            strategy_id=strategy_id,
            display_name=display_name,
            archetype=StrategyArchetype.SCALPING,
            symbols=symbols,
            timeframe="1m",
            params=params,
            preferred_exchange=preferred_exchange,
        )
        self.band_multiplier = Decimal(str(band_multiplier))
        self.base_quantity = base_quantity
        self.min_spread_bps = Decimal(str(min_spread_bps))
        self._bars: Dict[str, deque[Bar]] = {}
        self._cvd: Dict[str, Decimal] = {}
        self._active_position: Dict[str, OrderSide] = {s: OrderSide.FLAT for s in symbols}
        self._entry_bar_index: Dict[str, int] = {s: 0 for s in symbols}
        self._bar_counter: Dict[str, int] = {s: 0 for s in symbols}
        self._regime_detector = QuantitativeRegimeDetector(period=20)
        from tango.core.fast_core import FastNativeRingBuffer
        self._ring_buffers: Dict[str, FastNativeRingBuffer] = {}

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        if not self._is_active or bar.symbol not in self.symbols:
            return None

        sym = bar.symbol
        self._bar_counter[sym] = self._bar_counter.get(sym, 0) + 1
        regime = self._regime_detector.update(bar)

        if sym not in self._ring_buffers:
            from tango.core.fast_core import FastNativeRingBuffer
            self._ring_buffers[sym] = FastNativeRingBuffer(capacity=60)
            self._bars[sym] = deque(maxlen=60)
            self._cvd[sym] = Decimal("0")
            self._active_position[sym] = OrderSide.FLAT

        self._bars[sym].append(bar)
        typical_p = float((bar.high + bar.low + bar.close) / Decimal("3"))
        vol_f = float(bar.volume)
        self._ring_buffers[sym].push(typical_p, vol_f)

        # Approximate CVD from candle structure (Close vs Open)
        vol_delta = (bar.volume if bar.is_bullish else -bar.volume) * Decimal("0.65")
        self._cvd[sym] += vol_delta

        if len(self._bars[sym]) < 15:
            return None

        # C++ Accelerated VWAP and StDev calculation
        vwap_f, stdev_f = self._ring_buffers[sym].compute_vwap()
        if vwap_f <= 0.0 or stdev_f <= 0.0:
            return None

        vwap = Decimal(str(round(vwap_f, 4)))
        stdev = Decimal(str(round(stdev_f, 4)))

        # Dynamic bands
        upper_band = vwap + (stdev * self.band_multiplier)
        lower_band = vwap - (stdev * self.band_multiplier)
        upper_stop = vwap + (stdev * Decimal("2.5"))
        lower_stop = vwap - (stdev * Decimal("2.5"))

        if vwap <= Decimal("0"):
            return None

        spread_bps = (stdev * self.band_multiplier / vwap) * Decimal("10000")

        # --- Active Trade Management (Exits) ---
        current_pos = self._active_position.get(sym, OrderSide.FLAT)
        if current_pos == OrderSide.LONG:
            bars_held = self._bar_counter[sym] - self._entry_bar_index.get(sym, 0)
            # Midline Mean-Reversion Target Achieved
            if bar.close >= vwap:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=self.base_quantity,
                    confidence=0.95,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "TAKE_PROFIT_VWAP_MIDLINE", "vwap": float(vwap)},
                )
            # Structural Invalidation Stop
            elif bar.close <= lower_stop:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=self.base_quantity,
                    confidence=0.98,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "STOP_LOSS_OUTER_BAND", "stop": float(lower_stop)},
                )
            # Time-decay exit: don't let a scalping mean-reversion become a trapped swing
            elif bars_held > 15:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=self.base_quantity,
                    confidence=0.80,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "TIME_DECAY_EXPIRATION", "bars_held": bars_held},
                )

        elif current_pos == OrderSide.SHORT:
            bars_held = self._bar_counter[sym] - self._entry_bar_index.get(sym, 0)
            # Midline Mean-Reversion Target Achieved
            if bar.close <= vwap:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=self.base_quantity,
                    confidence=0.95,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "TAKE_PROFIT_VWAP_MIDLINE", "vwap": float(vwap)},
                )
            # Structural Invalidation Stop
            elif bar.close >= upper_stop:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=self.base_quantity,
                    confidence=0.98,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "STOP_LOSS_OUTER_BAND", "stop": float(upper_stop)},
                )
            elif bars_held > 15:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=self.base_quantity,
                    confidence=0.80,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "TIME_DECAY_EXPIRATION", "bars_held": bars_held},
                )

        # --- New Entries (Permission Gated) ---
        # Minimum volatility spread required to clear round-trip taker friction (11 bps)
        if spread_bps < self.min_spread_bps:
            return None

        # Bullish Absorption: Price pierced below lower band, candle closed back up with positive CVD
        # Regime Gate: Do not buy if regime is strong TRENDING_DOWN (Step 4.1.5: avoid catching falling knives)
        if regime != RegimeType.TRENDING_DOWN and bar.low <= lower_band and bar.is_bullish and vol_delta > 0:
            self._active_position[sym] = OrderSide.LONG
            self._entry_bar_index[sym] = self._bar_counter[sym]
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.LONG,
                desired_quantity=self.base_quantity,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=bar.close,
                stop_loss=lower_stop,
                take_profit=vwap,
                metadata={
                    "vwap": float(vwap),
                    "lower_band": float(lower_band),
                    "cvd_delta": float(vol_delta),
                    "setup": "BULLISH_VWAP_ABSORPTION",
                },
            )

        # Bearish Exhaustion: Price pierced above upper band, candle closed down with negative CVD
        # Regime Gate: Do not short if regime is strong TRENDING_UP
        elif regime != RegimeType.TRENDING_UP and bar.high >= upper_band and not bar.is_bullish and vol_delta < 0:
            self._active_position[sym] = OrderSide.SHORT
            self._entry_bar_index[sym] = self._bar_counter[sym]
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.SHORT,
                desired_quantity=self.base_quantity,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=bar.close,
                stop_loss=upper_stop,
                take_profit=vwap,
                metadata={
                    "vwap": float(vwap),
                    "upper_band": float(upper_band),
                    "cvd_delta": float(vol_delta),
                    "setup": "BEARISH_VWAP_EXHAUSTION",
                },
            )

        return None

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return None
