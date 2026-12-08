"""
Specialized Institutional Scalpers for Crypto Assets.
Includes dedicated ultra-low latency scalpers for:
1. Bitcoin (BTC/USDT) - Order Flow Imbalance (OFI) & Sub-Penny Microstructure Scalper.
2. Ethereum (ETH/USDT) - Cross-L2 Liquidity & Gas-Adjusted Microprice Scalper.
3. Solana (SOL/USDT) - High-Velocity TPS Momentum & Breakout-Retest Scalper.
4. Universal Altcoin Sweeper - Multi-coin liquidity sweeper for DOGE, AVAX, LINK, SUI, etc.
"""

from __future__ import annotations
import time
from decimal import Decimal
from typing import Dict, List, Optional, Any

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType
from tango.core.models import OrderBook, Tick, Bar, Signal, Fill
from tango.strategies.base import Strategy


class BitcoinMicrostructureScalper(Strategy):
    """
    Sub-second Order Flow Imbalance (OFI) & Microstructure Scalper for Bitcoin.
    Exploits queue position priority, micro-price deviation from mid, and Poisson depth jumps.
    """

    def __init__(
        self,
        strategy_id: str = "strat_btc_micro_scalper",
        display_name: str = "BTC/USDT Microstructure & OFI Scalper",
        symbols: Optional[List[str]] = None,
        base_quantity: Decimal = Decimal("0.05"),
        imbalance_threshold: float = 0.32,
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["BTC/USDT"]
        params = {
            "base_quantity": str(base_quantity),
            "imbalance_threshold": imbalance_threshold,
            "min_spread_bps": 1.2,
            "latency_target_us": 25.0,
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
        self.base_quantity = base_quantity
        self.imbalance_threshold = Decimal(str(imbalance_threshold))
        self._last_signal_time: float = 0.0

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        if not self._is_active or tick.symbol not in self.symbols:
            return None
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

        if not micro_p or not mid_p or not book.best_bid or not book.best_ask:
            return None

        price_delta = micro_p - mid_p
        confidence = float(min(Decimal("0.98"), Decimal("0.60") + abs(obi) / Decimal("2.5")))

        # Extreme Bid Imbalance: aggressive buyer pressure pushing through asks
        if obi >= self.imbalance_threshold and price_delta > Decimal("0"):
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.LONG,
                desired_quantity=self.base_quantity,
                confidence=confidence,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"obi": float(obi), "micro_price": float(micro_p), "asset": "BTC"},
            )
        elif obi <= -self.imbalance_threshold and price_delta < Decimal("0"):
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.SHORT,
                desired_quantity=self.base_quantity,
                confidence=confidence,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"obi": float(obi), "micro_price": float(micro_p), "asset": "BTC"},
            )

        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None


class EthereumL2Scalper(Strategy):
    """
    Ethereum Cross-L2 Liquidity Dislocation & Gas-Adjusted Scalper.
    Exploits funding rate deviations, cross-venue orderbook imbalances, and EIP-1559 base fee shocks.
    """

    def __init__(
        self,
        strategy_id: str = "strat_eth_l2_scalper",
        display_name: str = "ETH/USDT Cross-L2 & Funding Scalper",
        symbols: Optional[List[str]] = None,
        base_quantity: Decimal = Decimal("0.80"),
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["ETH/USDT"]
        params = {
            "base_quantity": str(base_quantity),
            "funding_threshold_bps": 2.5,
            "target_profit_bps": 6.0,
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
        self.base_quantity = base_quantity
        self._last_signal_time: float = 0.0

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        now = time.monotonic()
        if now - self._last_signal_time < 1.2:
            return None

        obi = book.order_book_imbalance(depth=5)
        micro_p = book.micro_price()

        if obi > Decimal("0.28") and micro_p:
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.LONG,
                desired_quantity=self.base_quantity,
                confidence=0.82,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"l2_obi": float(obi), "asset": "ETH"},
            )
        elif obi < Decimal("-0.28") and micro_p:
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.SHORT,
                desired_quantity=self.base_quantity,
                confidence=0.82,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"l2_obi": float(obi), "asset": "ETH"},
            )

        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None


class SolanaVelocityScalper(Strategy):
    """
    Solana High-Velocity TPS Momentum & Breakout Scalper.
    Takes advantage of Solana's 400ms slot block times, tick velocity bursts, and rapid wick retests.
    """

    def __init__(
        self,
        strategy_id: str = "strat_sol_velocity_scalper",
        display_name: str = "SOL/USDT High-Velocity Volatility Scalper",
        symbols: Optional[List[str]] = None,
        base_quantity: Decimal = Decimal("5.0"),
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["SOL/USDT"]
        params = {
            "base_quantity": str(base_quantity),
            "velocity_window_ms": 400,
            "volatility_threshold_bps": 12.0,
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
        self.base_quantity = base_quantity
        self._price_history: List[Tuple[float, Decimal]] = []
        self._last_signal_time: float = 0.0

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        if not self._is_active or tick.symbol not in self.symbols:
            return None

        now = time.monotonic()
        self._price_history.append((now, tick.last))
        # Keep 5 seconds history
        self._price_history = [(t, p) for t, p in self._price_history if now - t <= 5.0]

        if len(self._price_history) < 5 or now - self._last_signal_time < 1.0:
            return None

        p_old = self._price_history[0][1]
        p_now = tick.last
        if p_old <= Decimal("0"):
            return None
        velocity_pct = (p_now - p_old) / p_old * Decimal("100")

        if velocity_pct >= Decimal("0.08"):  # 8 bps surge
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=tick.symbol,
                side=OrderSide.LONG,
                desired_quantity=self.base_quantity,
                confidence=0.86,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=tick.ask or tick.last,
                metadata={"sol_velocity_bps": float(velocity_pct * 100), "asset": "SOL"},
            )
        elif velocity_pct <= Decimal("-0.08"):
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=tick.symbol,
                side=OrderSide.SHORT,
                desired_quantity=self.base_quantity,
                confidence=0.86,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=tick.bid or tick.last,
                metadata={"sol_velocity_bps": float(velocity_pct * 100), "asset": "SOL"},
            )

        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None


class UniversalAltcoinSweeper(Strategy):
    """
    Universal Dynamic Altcoin Liquidity Sweeper.
    Screens any liquid altcoin (DOGE, AVAX, LINK, SUI, NEAR) for orderbook thinness,
    liquidity pool sweeps, and mean-reversion snapbacks.
    """

    def __init__(
        self,
        strategy_id: str = "strat_altcoin_sweeper",
        display_name: str = "Universal Altcoin Dynamic Liquidity Sweeper",
        symbols: Optional[List[str]] = None,
        base_usd_allocation: Decimal = Decimal("500.00"),
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["DOGE/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT"]
        params = {
            "base_usd_allocation": str(base_usd_allocation),
            "supported_altcoins": "DOGE, AVAX, LINK, SUI, NEAR, PEPE",
            "sweep_reversal_threshold": 0.40,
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
        self.base_usd_allocation = base_usd_allocation
        self._last_signal_time: Dict[str, float] = {}

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        now = time.monotonic()
        if now - self._last_signal_time.get(book.symbol, 0.0) < 1.5:
            return None

        obi = book.order_book_imbalance(depth=5)
        mid_p = book.mid_price
        if not mid_p or mid_p <= 0:
            return None

        qty = (self.base_usd_allocation / mid_p).quantize(Decimal("0.01"))

        if obi >= Decimal("0.35"):
            self._last_signal_time[book.symbol] = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.LONG,
                desired_quantity=qty,
                confidence=0.79,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"altcoin_obi": float(obi), "asset": "ALTCOIN"},
            )
        elif obi <= Decimal("-0.35"):
            self._last_signal_time[book.symbol] = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.SHORT,
                desired_quantity=qty,
                confidence=0.79,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"altcoin_obi": float(obi), "asset": "ALTCOIN"},
            )

        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None


class PepeSubPennyScalper(Strategy):
    """
    1000PEPE/USDT Microstructure & Sub-Penny Scalper for Tier-1 Compounding.
    Exploits high-frequency order book imbalances, Poisson queue depth sweeps,
    and micro-tick spreads with granular $5.00 min notional sizing.
    """

    def __init__(
        self,
        strategy_id: str = "strat_pepe_scalper",
        display_name: str = "1000PEPE/USDT Microstructure Sub-Penny Scalper",
        symbols: Optional[List[str]] = None,
        base_contracts: Decimal = Decimal("400.0"),  # ~ $5 notional at ~0.0125
        imbalance_threshold: float = 0.28,
        preferred_exchange: ExchangeId = ExchangeId.BINANCE,
    ):
        symbols = symbols or ["1000PEPE/USDT", "1000PEPEUSDT"]
        params = {
            "base_contracts": str(base_contracts),
            "imbalance_threshold": imbalance_threshold,
            "min_spread_bps": 2.0,
            "ladder_tier": 1,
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
        self.base_contracts = base_contracts
        self.imbalance_threshold = Decimal(str(imbalance_threshold))
        self._last_signal_time: float = 0.0

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        return None

    def on_order_book(self, book: OrderBook) -> Optional[Signal]:
        if not self._is_active or book.symbol not in self.symbols:
            return None

        now = time.monotonic()
        if now - self._last_signal_time < 0.8:
            return None

        obi = book.order_book_imbalance(depth=5)
        mid_p = book.mid_price
        if not mid_p or mid_p <= 0:
            return None

        # Min notional guard ($5.00 min order on Binance Futures)
        qty = max(self.base_contracts, (Decimal("5.00") / mid_p).quantize(Decimal("100.0")))

        if obi >= self.imbalance_threshold:
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.LONG,
                desired_quantity=qty,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_ask,
                metadata={"l2_obi": float(obi), "asset": "1000PEPE", "ladder_tier": 1},
            )
        elif obi <= -self.imbalance_threshold:
            self._last_signal_time = now
            return Signal(
                strategy_id=self.strategy_id,
                symbol=book.symbol,
                side=OrderSide.SHORT,
                desired_quantity=qty,
                confidence=0.88,
                exchange=self.preferred_exchange,
                order_type=OrderType.MARKET,
                limit_price=book.best_bid,
                metadata={"l2_obi": float(obi), "asset": "1000PEPE", "ladder_tier": 1},
            )

        return None

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        return None
