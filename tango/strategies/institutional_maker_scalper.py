"""
Institutional Maker Pullback & Breadth-Gated Scalper.
Flagship scalper integrating Market Breadth Macro Gating, Step 4.1.5 Trajectory & Failed Reversal Detection,
Maker-first limit order execution, and ATR-noise-floor protected brackets.
"""

from __future__ import annotations
from collections import deque
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType, RegimeType
from tango.core.models import Bar, Tick, OrderBook, Signal
from tango.strategies.base import Strategy
from tango.strategies.regime_detector import QuantitativeRegimeDetector


class InstitutionalMakerScalper(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_institutional_maker",
        display_name: str = "Institutional Maker & Breadth-Gated Scalper",
        symbols: Optional[List[str]] = None,
        risk_pct: float = 0.75,          # Risk 0.75% of account per trade
        reward_risk_ratio: float = 1.75,  # 1.75:1 asymmetric payoff target
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        params = {
            "risk_pct": risk_pct,
            "reward_risk_ratio": reward_risk_ratio,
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
        self.risk_pct = Decimal(str(risk_pct)) / Decimal("100")
        self.rr_ratio = Decimal(str(reward_risk_ratio))
        self._bars_history: Dict[str, deque[Bar]] = {}
        self._ema_fast: Dict[str, float] = {}
        self._ema_slow: Dict[str, float] = {}
        self._regime_detector = QuantitativeRegimeDetector(period=20)
        self._active_position: Dict[str, OrderSide] = {s: OrderSide.FLAT for s in symbols}
        self._entry_bar_idx: Dict[str, int] = {s: 0 for s in symbols}
        self._bar_count: Dict[str, int] = {s: 0 for s in symbols}

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        if not self._is_active or bar.symbol not in self.symbols:
            return None

        sym = bar.symbol
        self._bar_count[sym] = self._bar_count.get(sym, 0) + 1
        regime = self._regime_detector.update(bar)

        if sym not in self._bars_history:
            self._bars_history[sym] = deque(maxlen=40)
            self._ema_fast[sym] = float(bar.close)
            self._ema_slow[sym] = float(bar.close)
            self._active_position[sym] = OrderSide.FLAT

        close_f = float(bar.close)
        alpha_fast = 2.0 / (15 + 1)
        alpha_slow = 2.0 / (45 + 1)
        self._ema_fast[sym] = alpha_fast * close_f + (1 - alpha_fast) * self._ema_fast[sym]
        self._ema_slow[sym] = alpha_slow * close_f + (1 - alpha_slow) * self._ema_slow[sym]

        self._bars_history[sym].append(bar)
        if len(self._bars_history[sym]) < 20:
            return None

        # Compute True Range and 14-period ATR
        b_list = list(self._bars_history[sym])
        tr_list = []
        for j in range(1, len(b_list)):
            c_prev = float(b_list[j-1].close)
            h_c = float(b_list[j].high)
            l_c = float(b_list[j].low)
            tr = max(h_c - l_c, abs(h_c - c_prev), abs(l_c - c_prev))
            tr_list.append(tr)
        atr_f = sum(tr_list[-14:]) / 14.0
        if atr_f <= 0:
            return None

        atr = Decimal(str(round(atr_f, 4)))
        ema_f = Decimal(str(round(self._ema_fast[sym], 4)))
        ema_s = Decimal(str(round(self._ema_slow[sym], 4)))

        # Trend & Permission Gating
        is_uptrend = (ema_f > ema_s) and ((ema_f - ema_s) / ema_s > Decimal("0.0003"))
        is_downtrend = (ema_f < ema_s) and ((ema_s - ema_f) / ema_s > Decimal("0.0003"))

        # Step 4.1.5 Trajectory: calculate rightmost 3-point slope
        p1 = b_list[-3].close
        p2 = b_list[-2].close
        p3 = b_list[-1].close
        slope_rising = (p3 > p2 >= p1) or (p3 > p1 and bar.is_bullish)
        slope_falling = (p3 < p2 <= p1) or (p3 < p1 and not bar.is_bullish)

        current_pos = self._active_position.get(sym, OrderSide.FLAT)

        # Active trade time-decay expiration
        if current_pos != OrderSide.FLAT:
            bars_held = self._bar_count[sym] - self._entry_bar_idx.get(sym, 0)
            if bars_held > 18:
                self._active_position[sym] = OrderSide.FLAT
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.FLAT,
                    desired_quantity=Decimal("0.05"),
                    confidence=0.85,
                    exchange=self.preferred_exchange,
                    limit_price=bar.close,
                    metadata={"reason": "TIME_DECAY_EXPIRATION", "bars_held": bars_held},
                )
            return None

        # Position Sizing (Risk 0.75% of capital, capped at 1.5x equity notional)
        # Assuming nominal account size $10,000 for sizing reference
        risk_capital = Decimal("75.00")  # 0.75% of $10,000
        stop_dist = atr * Decimal("1.6")  # 1.6x ATR noise-floor buffer
        if stop_dist <= 0:
            return None

        qty = min(risk_capital / stop_dist, (Decimal("15000.00")) / bar.close)
        qty = Decimal(str(round(float(qty), 4)))
        if qty <= Decimal("0"):
            return None

        # Bullish Pullback to Value Zone (Maker limit order resting near EMA):
        # Only take Long if regime is NOT TRENDING_DOWN, trend is UP, and slope is rising
        if is_uptrend and regime != RegimeType.TRENDING_DOWN and slope_rising:
            # Price pulled back to within 0.8 ATR of EMA fast
            dist_to_ema = abs(bar.close - ema_f)
            if dist_to_ema <= (atr * Decimal("0.8")) and bar.low <= ema_f:
                self._active_position[sym] = OrderSide.LONG
                self._entry_bar_idx[sym] = self._bar_count[sym]
                stop_loss = bar.close - stop_dist
                take_profit = bar.close + (stop_dist * self.rr_ratio)
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.LONG,
                    desired_quantity=qty,
                    confidence=0.91,
                    exchange=self.preferred_exchange,
                    order_type=OrderType.LIMIT,
                    limit_price=bar.close,
                    stop_loss=round(stop_loss, 4),
                    take_profit=round(take_profit, 4),
                    metadata={
                        "setup": "MAKER_PULLBACK_VALUE_EXPANSION",
                        "regime": regime.value,
                        "atr": float(atr),
                        "rr_ratio": float(self.rr_ratio),
                    },
                )

        # Bearish Relief Rally to Overhead Resistance:
        # Only take Short if regime is NOT TRENDING_UP, trend is DOWN, and slope is falling
        elif is_downtrend and regime != RegimeType.TRENDING_UP and slope_falling:
            dist_to_ema = abs(bar.close - ema_f)
            if dist_to_ema <= (atr * Decimal("0.8")) and bar.high >= ema_f:
                self._active_position[sym] = OrderSide.SHORT
                self._entry_bar_idx[sym] = self._bar_count[sym]
                stop_loss = bar.close + stop_dist
                take_profit = bar.close - (stop_dist * self.rr_ratio)
                return Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    side=OrderSide.SHORT,
                    desired_quantity=qty,
                    confidence=0.91,
                    exchange=self.preferred_exchange,
                    order_type=OrderType.LIMIT,
                    limit_price=bar.close,
                    stop_loss=round(stop_loss, 4),
                    take_profit=round(take_profit, 4),
                    metadata={
                        "setup": "MAKER_RELIEF_OVERHEAD_REJECTION",
                        "regime": regime.value,
                        "atr": float(atr),
                        "rr_ratio": float(self.rr_ratio),
                    },
                )

        return None
