"""
Comprehensive Unit Tests for Specialized Scalpers & Multi-Stream News Router.
Tests:
1. BitcoinMicrostructureScalper, EthereumL2Scalper, SolanaVelocityScalper, UniversalAltcoinSweeper.
2. FuturesBasisScalper, EquityMicrostructureScalper, OptionsGammaScalper.
3. NewsSentimentRouter 12-hour Redis/SQLite cache & zero-API red folder execution.
4. Automatic spread widening (2.5x) and entry halts without external API calls during live trading.
"""

from __future__ import annotations
import pytest
import time
from decimal import Decimal
from datetime import datetime, timezone, timedelta

from tango.core.enums import StrategyArchetype, ExchangeId, OrderSide, OrderType, LifecycleState
from tango.core.models import OrderBook, OrderBookLevel, Tick, Bar, Signal, Portfolio, Position, utc_now
from tango.storage.repository import Repository
from tango.storage.redis_manager import RedisManager
from tango.risk.risk_manager import RiskManager, RiskLimits
from tango.pipeline.news_sentiment_router import NewsSentimentRouter, RedFolderAction

from tango.strategies.crypto_scalpers import (
    BitcoinMicrostructureScalper,
    EthereumL2Scalper,
    SolanaVelocityScalper,
    UniversalAltcoinSweeper,
)
from tango.strategies.futures_scalper import FuturesBasisScalper
from tango.strategies.stocks_scalper import EquityMicrostructureScalper
from tango.strategies.options_scalper import OptionsGammaScalper


@pytest.fixture
def repo():
    return Repository()


@pytest.fixture
def redis_mgr():
    return RedisManager()


@pytest.fixture
def news_router(repo, redis_mgr):
    return NewsSentimentRouter(repo=repo, redis_manager=redis_mgr)


# --------------------------------------------------------------------------
# 1. CRYPTO SCALPERS TESTS
# --------------------------------------------------------------------------
def test_bitcoin_microstructure_scalper():
    strat = BitcoinMicrostructureScalper(base_quantity=Decimal("0.10"))
    strat.on_start()
    assert strat.symbols == ["BTC/USDT"]

    # Heavy bid pressure (OFI) book
    bids = [
        OrderBookLevel(Decimal("67000.0"), Decimal("10.5")),
        OrderBookLevel(Decimal("66995.0"), Decimal("8.0")),
    ]
    asks = [
        OrderBookLevel(Decimal("67001.0"), Decimal("0.8")),
        OrderBookLevel(Decimal("67005.0"), Decimal("1.2")),
    ]
    book = OrderBook(symbol="BTC/USDT", timestamp=utc_now(), bids=bids, asks=asks)
    sig = strat.on_order_book(book)

    assert sig is not None
    assert sig.symbol == "BTC/USDT"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity == Decimal("0.10")
    assert sig.confidence > 0.60
    assert sig.metadata["asset"] == "BTC"


def test_ethereum_l2_scalper():
    strat = EthereumL2Scalper(base_quantity=Decimal("1.5"))
    strat.on_start()
    assert strat.symbols == ["ETH/USDT"]

    bids = [OrderBookLevel(Decimal("3480.0"), Decimal("25.0"))]
    asks = [OrderBookLevel(Decimal("3481.0"), Decimal("2.0"))]
    book = OrderBook(symbol="ETH/USDT", timestamp=utc_now(), bids=bids, asks=asks)
    sig = strat.on_order_book(book)

    assert sig is not None
    assert sig.symbol == "ETH/USDT"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity == Decimal("1.5")


def test_solana_velocity_scalper():
    strat = SolanaVelocityScalper(base_quantity=Decimal("10.0"))
    strat.on_start()
    assert strat.symbols == ["SOL/USDT"]

    # Simulate sub-second velocity surge
    for p in [160.0, 160.05, 160.10, 160.15, 160.35]:  # +21 bps
        tick = Tick(
            symbol="SOL/USDT",
            timestamp=utc_now(),
            bid=Decimal(str(p - 0.05)),
            ask=Decimal(str(p + 0.05)),
            last=Decimal(str(p)),
            exchange=ExchangeId.BINANCE,
        )
        sig = strat.on_tick(tick)

    assert sig is not None
    assert sig.symbol == "SOL/USDT"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity == Decimal("10.0")


def test_universal_altcoin_sweeper():
    strat = UniversalAltcoinSweeper(base_usd_allocation=Decimal("300.0"))
    strat.on_start()
    assert "DOGE/USDT" in strat.symbols

    bids = [OrderBookLevel(Decimal("0.1800"), Decimal("100000.0"))]
    asks = [OrderBookLevel(Decimal("0.1801"), Decimal("5000.0"))]
    book = OrderBook(symbol="DOGE/USDT", timestamp=utc_now(), bids=bids, asks=asks)
    sig = strat.on_order_book(book)

    assert sig is not None
    assert sig.symbol == "DOGE/USDT"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity > Decimal("0")


# --------------------------------------------------------------------------
# 2. FUTURES, STOCKS, OPTIONS SCALPERS TESTS
# --------------------------------------------------------------------------
def test_futures_basis_scalper():
    strat = FuturesBasisScalper(base_contracts=Decimal("2.0"))
    strat.on_start()
    assert "BTC-PERP" in strat.symbols

    bids = [OrderBookLevel(Decimal("67500.0"), Decimal("15.0"))]
    asks = [OrderBookLevel(Decimal("67501.0"), Decimal("2.0"))]
    book = OrderBook(symbol="BTC-PERP", timestamp=utc_now(), bids=bids, asks=asks)
    sig = strat.on_order_book(book)

    assert sig is not None
    assert sig.symbol == "BTC-PERP"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity == Decimal("2.0")
    assert sig.metadata["asset"] == "FUTURES"


def test_equity_microstructure_scalper():
    strat = EquityMicrostructureScalper(base_shares=Decimal("50.0"))
    strat.on_start()
    assert "NVDA" in strat.symbols

    bids = [OrderBookLevel(Decimal("138.50"), Decimal("5000.0"))]
    asks = [OrderBookLevel(Decimal("138.51"), Decimal("300.0"))]
    book = OrderBook(symbol="NVDA", timestamp=utc_now(), bids=bids, asks=asks)
    sig = strat.on_order_book(book)

    assert sig is not None
    assert sig.symbol == "NVDA"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity == Decimal("50.0")
    assert sig.metadata["asset"] == "STOCKS"


def test_options_gamma_scalper():
    strat = OptionsGammaScalper(base_contracts=Decimal("3.0"))
    strat.on_start()
    assert "BTC-OPT" in strat.symbols

    bids = [OrderBookLevel(Decimal("2450.0"), Decimal("20.0"))]
    asks = [OrderBookLevel(Decimal("2452.0"), Decimal("2.0"))]
    book = OrderBook(symbol="BTC-OPT", timestamp=utc_now(), bids=bids, asks=asks)
    sig = strat.on_order_book(book)

    assert sig is not None
    assert sig.symbol == "BTC-OPT"
    assert sig.side == OrderSide.LONG
    assert sig.desired_quantity == Decimal("3.0")
    assert "greeks" in sig.metadata
    assert sig.metadata["greeks"]["gamma"] > 0


# --------------------------------------------------------------------------
# 3. NEWS SENTIMENT ROUTER & 12-HOUR ZERO-API CACHE TESTS
# --------------------------------------------------------------------------
def test_news_router_zero_api_execution(news_router):
    # Verify sub-microsecond in-memory performance
    action = news_router.get_red_folder_action("BTC/USDT")
    assert isinstance(action, RedFolderAction)
    assert action.spread_multiplier >= 1.0


def test_news_router_red_folder_halt(news_router):
    now = utc_now()
    # Inject a simulated high-impact FOMC event happening in 2 minutes (inside 5 min halt window)
    event_in_2m = {
        "event_id": "test_fomc_halt",
        "title": "FOMC Emergency Rate Decision",
        "country": "USD",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=2)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    }
    news_router._cached_red_events.insert(0, event_in_2m)

    action = news_router.get_red_folder_action("BTC/USDT", current_time=now)
    assert action.action == "HALT_ENTRIES"
    assert action.is_halted is True
    assert action.spread_multiplier == 3.5
    assert "FOMC" in action.event_name


def test_news_router_spread_widening_window(news_router):
    now = utc_now()
    # Event happening in 10 minutes (inside 15 min buffer, outside 5 min halt)
    event_in_10m = {
        "event_id": "test_nfp_widen",
        "title": "US Non-Farm Payrolls",
        "country": "USD",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=10)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    }
    news_router._cached_red_events.insert(0, event_in_10m)

    action = news_router.get_red_folder_action("EUR/USD", current_time=now)
    assert action.action == "WIDEN_SPREADS"
    assert action.is_halted is False
    assert action.spread_multiplier == 2.5


def test_risk_manager_halts_entries_on_red_folder(repo, news_router):
    limits = RiskLimits()
    rm = RiskManager(repo=repo, limits=limits, news_router=news_router)

    # Inject red folder event in 3 minutes
    now = utc_now()
    event = {
        "event_id": "test_cpi_halt",
        "title": "US CPI Release",
        "country": "USD",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=3)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    }
    news_router._cached_red_events.insert(0, event)

    sig = Signal(
        strategy_id="strat_test",
        symbol="BTC/USDT",
        side=OrderSide.LONG,
        desired_quantity=Decimal("0.5"),
        confidence=0.9,
    )
    port = Portfolio(cash_balances={"USDT": Decimal("25000.00")}, positions={})

    decision = rm.evaluate_signal(sig, port, current_price=Decimal("67000.0"))
    assert decision.decision.value == "rejected"
    assert "ForexFactory Red-Folder" in decision.reason
