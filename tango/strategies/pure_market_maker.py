"""
Avellaneda-Stoikov Adaptive Pure Market Maker (PMM).
Ported and enhanced from Hummingbot PMM architecture.
Maintains two-sided liquidity while dynamically skewing quote prices to penalize inventory risk,
adapting spreads to real-time EWMA volatility, and blocking adverse selection from toxic order flows.
"""

from __future__ import annotations
import math
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import OrderBook, Tick, Bar, Signal, Fill
from tango.strategies.base import Strategy
from tango.core.fast_core import (
    calc_avellaneda_stoikov,
    calc_ewma_volatility,
    check_adverse_selection,
)


class AvellanedaStoikovPMM(Strategy):
    def __init__(
        self,
        strategy_id: str = "strat_pmm_avellaneda",
        display_name: str = "Avellaneda-Stoikov Adaptive PMM",
        symbols: Optional[List[str]] = None,
        risk_aversion_gamma: float = 0.1,    # Inventory risk aversion factor
        order_amount: Decimal = Decimal("0.02"),
        spread_bps: float = 8.0,              # Baseline spread 8 bps (0.08%)
        max_inventory: Decimal = Decimal("0.5"),
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["BTC/USDT", "ETH/USDT"]
        params = {
            "gamma": risk_aversion_gamma,
            "order_amount": str(order_amount),
            "spread_bps": spread_bps,
            "max_inventory": str(max_inventory),
        }
        super().__init__(
            strategy_id=strategy_id,
            display_name=display_name,
            archetype=StrategyArchetype.MARKET_MAKING,
            symbols=symbols,
            timeframe="tick",
            params=params,
            preferred_exchange=preferred_exchange,
        )
        self.gamma = Decimal(str(risk_aversion_gamma))
        self.order_amount = order_amount
        self.spread_bps = Decimal(str(spread_bps))
        self.max_inventory = max_inventory
        self._current_inventory: Dict[str, Decimal] = {s: Decimal("0") for s in symbols}
        self._last_quote_time: Dict[str, float] = {}
        # Dynamic EWMA Volatility tracking per symbol
        self._last_mid: Dict[str, float] = {}
        self._variance: Dict[str, float] = {s: 0.000004 for s in symbols}

    def on_fill(self, fill: Fill) -> None:
        sym = fill.symbol
        if sym in self._current_inventory:
            if fill.side in (OrderSide.BUY, OrderSide.LONG):
                self._current_inventory[sym] += fill.fill_quantity
            else:
                self._current_inventory[sym] -= fill.fill_quantity

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        sym = book.symbol
        mid = book.mid_price
        if not mid:
            return None

        now = time.monotonic()
        if now - self._last_quote_time.get(sym, 0.0) < 3.0:
            return None

        mid_f = float(mid)
        # Update rolling EWMA volatility
        last_m = self._last_mid.get(sym, mid_f)
        if last_m > 0 and mid_f > 0:
            ret = (mid_f - last_m) / last_m
            prev_var = self._variance.get(sym, 0.000004)
            self._variance[sym] = calc_ewma_volatility(prev_var, ret * ret, 0.94)
        self._last_mid[sym] = mid_f

        inv = self._current_inventory.get(sym, Decimal("0"))
        sigma_sq = max(1e-8, self._variance.get(sym, 0.000004))

        # Dynamic spread: widen in volatility bursts, tighten in quiet markets
        base_sigma = 0.002
        curr_sigma = math.sqrt(sigma_sq)
        vol_ratio = max(0.75, min(2.5, curr_sigma / base_sigma))
        effective_spread_bps = self.spread_bps * Decimal(str(round(vol_ratio, 4)))
        half_spread = (mid * (effective_spread_bps / Decimal("10000"))) / Decimal("2")

        # C++ Accelerated Avellaneda-Stoikov Calculation
        my_bid_f, my_ask_f, res_f = calc_avellaneda_stoikov(
            mid_f, float(inv), float(self.gamma), float(sigma_sq), float(half_spread)
        )
        my_bid = Decimal(str(round(my_bid_f, 4)))
        my_ask = Decimal(str(round(my_ask_f, 4)))
        reservation_price = Decimal(str(round(res_f, 4)))

        # Adverse Selection Check: protect against aggressive flow sweeping our quotes
        micro_p = book.micro_price()
        micro_f = float(micro_p) if micro_p else mid_f
        is_toxic_flow = check_adverse_selection(micro_f, mid_f, threshold_bps=4.0)

        self._last_quote_time[sym] = now

        # If inventory is excessively long, emit sell order to shed inventory
        if inv > (self.max_inventory * Decimal("0.7")):
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.SHORT,
                desired_quantity=self.order_amount,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.LIMIT,
                limit_price=round(my_ask, 2),
                metadata={
                    "inventory_skew": "SHED_LONG",
                    "reservation_price": float(reservation_price),
                    "vol_multiplier": vol_ratio,
                    "adverse_selection_guarded": is_toxic_flow,
                },
            )
        # If inventory is excessively short, emit buy order to replenish
        elif inv < -(self.max_inventory * Decimal("0.7")):
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=OrderSide.LONG,
                desired_quantity=self.order_amount,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.LIMIT,
                limit_price=round(my_bid, 2),
                metadata={
                    "inventory_skew": "REPLENISH_SHORT",
                    "reservation_price": float(reservation_price),
                    "vol_multiplier": vol_ratio,
                    "adverse_selection_guarded": is_toxic_flow,
                },
            )

        # Standard two-sided liquidity quote (steer away from toxic flow if active)
        if book.bids and book.asks:
            if is_toxic_flow:
                # Toxic burst upward: quote ask only (do not short into a surge)
                side = OrderSide.LONG if micro_f > mid_f else OrderSide.SHORT
            else:
                side = OrderSide.LONG if book.bids[0].quantity < book.asks[0].quantity else OrderSide.SHORT

            price = my_bid if side == OrderSide.LONG else my_ask
            return Signal(
                strategy_id=self.strategy_id,
                symbol=sym,
                side=side,
                desired_quantity=self.order_amount,
                confidence=0.82 if is_toxic_flow else 0.76,
                exchange=self.preferred_exchange,
                order_type=OrderType.LIMIT,
                limit_price=round(price, 2),
                metadata={
                    "mode": "PMM_PASSIVE_QUOTE",
                    "reservation_price": float(reservation_price),
                    "vol_multiplier": round(vol_ratio, 2),
                    "toxic_guarded": is_toxic_flow,
                },
            )
        return None

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None
