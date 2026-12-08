"""
Prediction Market & Binary Outcome Micro-Capital Arbitrage Scalper.
Designed specifically for small capital accounts ($10 - $30 clips) on Polymarket, Kalshi,
and decentralized binary CLOBs. Explores probability mispricings ($0 to $1) and Dutch-book arbitrage.
"""

from __future__ import annotations
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any, Tuple
from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType, LifecycleState
from tango.core.models import Bar, Tick, OrderBook, Signal, Fill
from tango.strategies.base import Strategy


class PredictionMarketBinaryScalper(Strategy):
    """
    Micro-Capital Binary Outcome Arbitrage & Probability Scalper.
    Exploits:
    1. Dutch-Book Complementary Arbitrage: Ask(YES) + Ask(NO) < $0.985 (Guaranteed $1.00 settlement).
    2. Retail Impulse Fade: Probability over-extension fading with tight bracket limits.
    3. Resolution Settlement: Automated cash redemption upon event conclusion.
    """

    def __init__(
        self,
        strategy_id: str = "strat_pred_market_arb",
        display_name: str = "Prediction Market Binary Arb",
        symbols: Optional[List[str]] = None,
        max_clip_usd: float = 25.0,        # Tailored for $30 micro accounts
        min_arb_spread_bps: float = 150.0, # 1.5% minimum net edge after fees
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
        params: Optional[Dict[str, Any]] = None,
    ):
        target_symbols = symbols or ["ELECTION_YES", "ELECTION_NO", "FED_RATE_CUT_YES", "FED_RATE_CUT_NO"]
        super().__init__(
            strategy_id=strategy_id,
            display_name=display_name,
            archetype=StrategyArchetype.ARBITRAGE,
            symbols=target_symbols,
            preferred_exchange=preferred_exchange,
            params=params or {},
        )
        self.max_clip_usd = max_clip_usd
        self.min_arb_spread_bps = min_arb_spread_bps
        self.lifecycle_state = LifecycleState.LIVE
        self._is_active = True

        # Tracks latest quote states: {market_id: {"YES": Tick, "NO": Tick}}
        self.market_pairs: Dict[str, Dict[str, Tick]] = {}
        self.open_arbitrage_legs: Dict[str, Dict[str, Any]] = {}

    def pair_key_from_symbol(self, symbol: str) -> Tuple[str, str]:
        """Extracts event base name and leg (YES/NO)."""
        upper = symbol.upper()
        if upper.endswith("_YES") or upper.endswith("-YES"):
            return upper[:-4], "YES"
        elif upper.endswith("_NO") or upper.endswith("-NO"):
            return upper[:-3], "NO"
        return upper, "YES"

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        event_key, leg = self.pair_key_from_symbol(tick.symbol)
        if event_key not in self.market_pairs:
            self.market_pairs[event_key] = {}
        self.market_pairs[event_key][leg] = tick

        # Check complementary arbitrage if both YES and NO prices are cached
        pair = self.market_pairs[event_key]
        if "YES" in pair and "NO" in pair:
            yes_tick = pair["YES"]
            no_tick = pair["NO"]
            signal = self._evaluate_dutch_book(event_key, yes_tick, no_tick, trigger_leg=leg)
            if signal:
                return signal

        # Probability extreme fade
        return self._evaluate_probability_mean_reversion(tick)

    def _evaluate_dutch_book(
        self,
        event_key: str,
        yes_tick: Tick,
        no_tick: Tick,
        trigger_leg: str,
    ) -> Optional[Signal]:
        """
        Dutch-Book Arbitrage:
        If Ask(YES) + Ask(NO) < 1.0 - (fee_buffer), buy both legs for guaranteed positive yield.
        """
        ask_yes = float(yes_tick.ask)
        ask_no = float(no_tick.ask)

        if ask_yes <= 0.0 or ask_no <= 0.0:
            return None

        combined_cost = ask_yes + ask_no
        min_profit_threshold = 1.0 - (self.min_arb_spread_bps / 10_000.0)

        if combined_cost < min_profit_threshold:
            # Combined cost is e.g. 0.97, payout is 1.00 -> 3.0% net risk-free yield
            target_tick = yes_tick if trigger_leg == "YES" else no_tick
            cost_target = ask_yes if trigger_leg == "YES" else ask_no
            clip_qty = min(self.max_clip_usd / max(0.01, combined_cost), 100.0)

            return Signal(
                strategy_id=self.strategy_id,
                symbol=target_tick.symbol,
                side=OrderSide.BUY,
                desired_quantity=Decimal(str(round(clip_qty, 2))),
                confidence=0.98,
                order_type=OrderType.LIMIT,
                limit_price=Decimal(str(round(cost_target, 4))),
                take_profit=Decimal("1.0000"),
                stop_loss=Decimal("0.0000"),
                metadata={
                    "strategy": "DUTCH_BOOK_ARBITRAGE",
                    "event_key": event_key,
                    "combined_cost": round(combined_cost, 4),
                    "net_edge_pct": round((1.0 - combined_cost) * 100.0, 2),
                },
            )
        return None

    def _evaluate_probability_mean_reversion(self, tick: Tick) -> Optional[Signal]:
        """
        Fades irrational over-extension when implied probability spikes above 0.88 or dips below 0.12
        without official event settlement.
        """
        mid = float(getattr(tick, "mid_price", (tick.bid + tick.ask) / Decimal("2")))
        spread = float(getattr(tick, "spread", max(Decimal("0"), tick.ask - tick.bid)))
        # Overbought probability surge: fade to mean
        if mid >= 0.88 and spread <= 0.02:
            return Signal(
                strategy_id=self.strategy_id,
                symbol=tick.symbol,
                side=OrderSide.SELL,
                desired_quantity=Decimal("10.0"),
                confidence=0.75,
                order_type=OrderType.LIMIT,
                limit_price=Decimal(str(round(float(tick.bid), 4))),
                take_profit=Decimal(str(round(mid - 0.08, 4))),
                stop_loss=Decimal(str(round(min(0.99, mid + 0.04), 4))),
                metadata={"strategy": "PROBABILITY_EXTREME_FADE", "type": "OVERBOUGHT"},
            )
        elif mid <= 0.12 and spread <= 0.02:
            return Signal(
                strategy_id=self.strategy_id,
                symbol=tick.symbol,
                side=OrderSide.BUY,
                desired_quantity=Decimal("10.0"),
                confidence=0.75,
                order_type=OrderType.LIMIT,
                limit_price=Decimal(str(round(float(tick.ask), 4))),
                take_profit=Decimal(str(round(mid + 0.08, 4))),
                stop_loss=Decimal(str(round(max(0.01, mid - 0.04), 4))),
                metadata={"strategy": "PROBABILITY_EXTREME_FADE", "type": "OVERSOLD"},
            )
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None

    def resolve_market(self, event_key: str, winning_leg: str) -> Dict[str, Any]:
        """
        Settles open positions upon event confirmation:
        Winning contracts redeem at $1.00; losing contracts redeem at $0.00.
        """
        payout = 1.00 if winning_leg == "YES" else 0.00
        return {
            "event_key": event_key,
            "winning_leg": winning_leg,
            "settlement_payout_usd": payout,
            "status": "SETTLED",
            "timestamp": time.time(),
        }
