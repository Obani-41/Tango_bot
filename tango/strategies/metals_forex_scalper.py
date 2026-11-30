"""
Metals & Forex High-Precision Tick Scalper.
Specialized for Gold (XAU/USD), Silver (XAG/USD), and major FX pairs on Exness.
Captures liquidity sweeps outside micro-ranges with tight stops and rapid target expansion.
"""

from __future__ import annotations
from collections import deque
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import Tick, Bar, OrderBook, Signal
from tango.strategies.base import Strategy


class MetalsForexScalper(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_metals_fx_scalper",
        display_name: str = "Metals & Forex Precision Tick Scalper",
        symbols: Optional[List[str]] = None,
        base_lots: Decimal = Decimal("0.10"),  # 0.10 standard lot
        pip_target: float = 8.0,               # Target 8 pips or $0.80 gold move
        stop_loss_pips: float = 3.0,           # 3 pips tight stop
        preferred_exchange: ExchangeId = ExchangeId.EXNESS,
    ):
        symbols = symbols or ["XAU/USD", "XAG/USD", "EUR/USD", "GBP/USD", "USD/JPY"]
        params = {
            "base_lots": str(base_lots),
            "pip_target": pip_target,
            "stop_loss_pips": stop_loss_pips,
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
        self.base_lots = base_lots
        self.pip_target = Decimal(str(pip_target))
        self.stop_loss_pips = Decimal(str(stop_loss_pips))
        self._ticks: Dict[str, deque[Tick]] = {}

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        if not self._is_active or tick.symbol not in self.symbols:
            return None

        sym = tick.symbol
        if sym not in self._ticks:
            self._ticks[sym] = deque(maxlen=30)
        self._ticks[sym].append(tick)

        if len(self._ticks[sym]) < 20:
            return None

        recent_ticks = list(self._ticks[sym])
        high_water = max((t.bid for t in recent_ticks[:-3]))
        low_water = min((t.ask for t in recent_ticks[:-3]))

        curr_bid = tick.bid
        curr_ask = tick.ask

        # Pip value unit
        pip_unit = Decimal("0.01") if ("JPY" in sym or "XAU" in sym or "XAG" in sym) else Decimal("0.0001")

        # Bullish Liquidity Sweep & Reclaim:
        # Tick plunged below low_water (sweeping sell-side liquidity), and current tick immediately bounced back above
        if recent_ticks[-2].ask < low_water and curr_bid > low_water:
            sl = curr_bid - (self.stop_loss_pips * pip_unit)
            tp = curr_bid + (self.pip_target * pip_unit)
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.LONG,
                desired_quantity=self.base_lots,
                confidence=0.91,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=curr_ask,
                stop_loss=round(sl, 4),
                take_profit=round(tp, 4),
                metadata={"sweep_level": float(low_water), "type": "LIQUIDITY_SWEEP_SPRING"},
            )

        # Bearish Liquidity Sweep & Reclaim:
        # Tick spiked above high_water (sweeping buy-side stops), and current tick rejected back down
        if recent_ticks[-2].bid > high_water and curr_ask < high_water:
            sl = curr_ask + (self.stop_loss_pips * pip_unit)
            tp = curr_ask - (self.pip_target * pip_unit)
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.SHORT,
                desired_quantity=self.base_lots,
                confidence=0.91,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=curr_bid,
                stop_loss=round(sl, 4),
                take_profit=round(tp, 4),
                metadata={"sweep_level": float(high_water), "type": "LIQUIDITY_SWEEP_UPTHRUST"},
            )

        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        if not self._is_active or bar.symbol not in self.symbols:
            return None
        # Pin-bar liquidity sweep on bar level
        pip_unit = Decimal("0.01") if ("JPY" in bar.symbol or "XAU" in bar.symbol or "XAG" in bar.symbol) else Decimal("0.0001")
        if bar.range > 0:
            lower_wick = min(bar.open, bar.close) - bar.low
            upper_wick = bar.high - max(bar.open, bar.close)
            # Bullish rejection pin bar (liquidity sweep of lows)
            if lower_wick > (bar.range * Decimal("0.55")):
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=bar.symbol,
                    side=OrderSide.LONG,
                    desired_quantity=self.base_lots,
                    confidence=0.89,
                    exchange=self.preferred_exchange,
                    order_type=OrderType.MARKET,
                    limit_price=bar.close,
                    stop_loss=bar.low - (self.stop_loss_pips * pip_unit),
                    take_profit=bar.close + (self.pip_target * pip_unit),
                    metadata={"pattern": "BAR_SPRING_PIN"},
                )
            elif upper_wick > (bar.range * Decimal("0.55")):
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=bar.symbol,
                    side=OrderSide.SHORT,
                    desired_quantity=self.base_lots,
                    confidence=0.89,
                    exchange=self.preferred_exchange,
                    order_type=OrderType.MARKET,
                    limit_price=bar.close,
                    stop_loss=bar.high + (self.stop_loss_pips * pip_unit),
                    take_profit=bar.close - (self.pip_target * pip_unit),
                    metadata={"pattern": "BAR_UPTHRUST_PIN"},
                )
        return None
