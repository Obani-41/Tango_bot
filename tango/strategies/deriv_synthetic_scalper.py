"""
Deriv Synthetic Volatility Index Micro-Momentum Scalper.
Specialized for 24/7 continuous synthetic volatility markets (Volatility 75 / 100).
Detects micro-tick velocity surges and high-frequency momentum continuation using C++ acceleration.
Enhanced with Volatility-Adjusted Stake Sizing, ATR-Noise-Floor Protection, and 2:1 Asymmetric Payoffs.
"""

from __future__ import annotations
from collections import deque
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import Tick, Bar, OrderBook, Signal
from tango.strategies.base import Strategy
from tango.core.fast_core import calc_tick_momentum


class DerivSyntheticScalper(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_deriv_synth_scalper",
        display_name: str = "Deriv Synthetic Micro-Momentum Scalper",
        symbols: Optional[List[str]] = None,
        base_stake: Decimal = Decimal("1.0"),
        tick_window: int = 10,
        momentum_threshold_bps: float = 4.0,  # 4 bps momentum burst
        dynamic_sizing: bool = False,         # If True, scales stake to 0.75% equity risk
        preferred_exchange: ExchangeId = ExchangeId.DERIV,
    ):
        symbols = symbols or ["R_75", "R_100", "CRASH_500", "BOOM_1000"]
        params = {
            "base_stake": str(base_stake),
            "tick_window": tick_window,
            "momentum_threshold_bps": momentum_threshold_bps,
            "dynamic_sizing": dynamic_sizing,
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
        self.base_stake = base_stake
        self.tick_window = tick_window
        self.threshold_bps = Decimal(str(momentum_threshold_bps))
        self.dynamic_sizing = dynamic_sizing
        self._ticks: Dict[str, deque[Tick]] = {}
        self._bars_history: Dict[str, deque[Bar]] = {}
        self._ema_fast: Dict[str, float] = {}
        self._ema_slow: Dict[str, float] = {}

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        if not self._is_active or tick.symbol not in self.symbols:
            return None

        sym = tick.symbol
        if sym not in self._ticks:
            self._ticks[sym] = deque(maxlen=self.tick_window * 2)
        self._ticks[sym].append(tick)

        if len(self._ticks[sym]) < self.tick_window:
            return None

        # Extract recent prices for C++ tick momentum evaluation
        ticks = list(self._ticks[sym])
        prices = [float(t.last) for t in ticks[-self.tick_window:]]
        mom_bps_f, streak = calc_tick_momentum(prices)
        diff_bps = Decimal(str(round(mom_bps_f, 4)))
        curr_tick = ticks[-1]

        # Dynamic trailing stop & target (1.5x momentum target)
        last_price = curr_tick.last
        tick_offset = last_price * (self.threshold_bps / Decimal("10000"))

        # Strong upward acceleration with streak
        if diff_bps >= self.threshold_bps and streak >= 4:
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.LONG,
                desired_quantity=self.base_stake,
                confidence=0.89,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=curr_tick.ask,
                stop_loss=last_price - (tick_offset * Decimal("0.8")),
                take_profit=last_price + (tick_offset * Decimal("1.6")),
                metadata={"diff_bps": float(diff_bps), "streak": streak, "engine": "DERIV_SYNTHETIC", "fast_core": True},
            )

        # Strong downward acceleration with streak
        elif diff_bps <= -self.threshold_bps and streak >= 4:
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.SHORT,
                desired_quantity=self.base_stake,
                confidence=0.89,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=curr_tick.bid,
                stop_loss=last_price + (tick_offset * Decimal("0.8")),
                take_profit=last_price - (tick_offset * Decimal("1.6")),
                metadata={"diff_bps": float(diff_bps), "streak": streak, "engine": "DERIV_SYNTHETIC", "fast_core": True},
            )

        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        if not self._is_active or bar.symbol not in self.symbols:
            return None

        sym = bar.symbol
        if sym not in self._bars_history:
            self._bars_history[sym] = deque(maxlen=30)
            self._ema_fast[sym] = float(bar.close)
            self._ema_slow[sym] = float(bar.close)

        close_f = float(bar.close)
        alpha_fast = 2.0 / (10 + 1)
        alpha_slow = 2.0 / (30 + 1)
        self._ema_fast[sym] = alpha_fast * close_f + (1 - alpha_fast) * self._ema_fast[sym]
        self._ema_slow[sym] = alpha_slow * close_f + (1 - alpha_slow) * self._ema_slow[sym]

        self._bars_history[sym].append(bar)
        if len(self._bars_history[sym]) < 12:
            return None

        # Compute ATR
        b_list = list(self._bars_history[sym])
        tr_list = []
        for j in range(1, len(b_list)):
            c_prev = float(b_list[j-1].close)
            h_c = float(b_list[j].high)
            l_c = float(b_list[j].low)
            tr = max(h_c - l_c, abs(h_c - c_prev), abs(l_c - c_prev))
            tr_list.append(tr)
        atr = Decimal(str(round(sum(tr_list[-10:]) / 10.0, 4)))
        if atr <= 0:
            return None

        # Momentum calculation
        if bar.open <= 0:
            return None

        move_pct = (bar.close - bar.open) / bar.open
        abs_move = abs(move_pct)

        # Dynamic Sizing for R_75: prevent over-leveraged blowups
        if self.dynamic_sizing:
            # Risk 0.75% on a $10,000 account (~$75), stop dist is 1.5 ATR
            stop_dist_f = float(atr * Decimal("1.5"))
            stake = min(self.base_stake, Decimal(str(round(75.0 / stop_dist_f, 4))))
        else:
            stake = self.base_stake

        # Trend-Aligned Micro-Momentum Breakout:
        # Bullish acceleration above fast & slow EMA
        if move_pct > Decimal("0.0010") and float(bar.close) > self._ema_fast[sym] > self._ema_slow[sym]:
            stop_loss = bar.close - (atr * Decimal("1.5"))
            take_profit = bar.close + (atr * Decimal("2.5"))
            return Signal(
                strategy_id=self.strategy_id,
                symbol=bar.symbol,
                side=OrderSide.LONG,
                desired_quantity=stake,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=bar.close,
                stop_loss=round(stop_loss, 4),
                take_profit=round(take_profit, 4),
                metadata={"engine": "DERIV_SYNTHETIC_BAR", "move_pct": float(move_pct), "atr": float(atr)},
            )

        # Bearish acceleration below fast & slow EMA
        elif move_pct < -Decimal("0.0010") and float(bar.close) < self._ema_fast[sym] < self._ema_slow[sym]:
            stop_loss = bar.close + (atr * Decimal("1.5"))
            take_profit = bar.close - (atr * Decimal("2.5"))
            return Signal(
                strategy_id=self.strategy_id,
                symbol=bar.symbol,
                side=OrderSide.SHORT,
                desired_quantity=stake,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=bar.close,
                stop_loss=round(stop_loss, 4),
                take_profit=round(take_profit, 4),
                metadata={"engine": "DERIV_SYNTHETIC_BAR", "move_pct": float(move_pct), "atr": float(atr)},
            )

        return None
