"""
Comprehensive Test Suite for Global Current Affairs, Geopolitical & News Sentiment Feeds.
Tests:
1. GDELTFeedProvider (DOC 2.0 & GKG emotional tone and geopolitical themes).
2. CentralBankRSSProvider (Fed, ECB, BoE, BoJ emergency monetary policy alerts).
3. NewsDataFeedProvider (Global financial news API).
4. FinnhubNewsProvider (Market buzz & bullish/bearish scores).
5. AlphaVantageSentimentProvider (AI-scored sentiment & ticker relevance).
6. StockDataSentimentProvider (Entity-level multi-asset sentiment).
7. FinageNewsProvider (Financial news tagging).
8. CryptoPanicSentimentProvider (Community votes & Crypto Panic Index).
9. ChinaMarketNewsProvider (AKShare A-shares & commodity futures sentiment).
10. EconomicCalendarProvider (Forex Factory 2-min Pre-News Volatility Halt).
11. NewsSentimentRouter:
    - Multi-source async polling in Python 3.13.
    - Regime Risk Gate: 'Sentiment as Risk Gate, Not a Tick Trigger'.
12. RiskManager & DecisionUnificationEngine integration.
"""

import pytest
import time
from datetime import timedelta
from decimal import Decimal

from tango.core.models import utc_now, Order, Position, Portfolio
from tango.core.enums import OrderSide, OrderType, ExchangeId
from tango.storage.repository import Repository
from tango.storage.redis_manager import RedisManager
from tango.pipeline.news_providers import (
    GDELTFeedProvider,
    CentralBankRSSProvider,
    NewsDataFeedProvider,
    FinnhubNewsProvider,
    AlphaVantageSentimentProvider,
    StockDataSentimentProvider,
    FinageNewsProvider,
    CryptoPanicSentimentProvider,
    ChinaMarketNewsProvider,
    EconomicCalendarProvider,
)
from tango.pipeline.news_sentiment_router import (
    NewsSentimentRouter,
    RedFolderAction,
    MacroRiskDecision,
    MacroSentimentScore,
)
from tango.pipeline.decision_unification import DecisionUnificationEngine, Signal
from tango.risk.risk_manager import RiskManager, RiskLimits


@pytest.fixture
def repo():
    return Repository()


@pytest.fixture
def news_router(repo):
    router = NewsSentimentRouter(repo=repo, redis_manager=RedisManager())
    return router


# -----------------------------------------------------------------------------
# 1. PROVIDER TESTS
# -----------------------------------------------------------------------------
@pytest.mark.anyio
async def test_gdelt_provider():
    provider = GDELTFeedProvider()
    articles = await provider.fetch_geopolitical_stream()
    assert len(articles) > 0
    assert -10.0 <= provider.latest_tone <= 10.0
    first = articles[0]
    assert first.provider == "gdelt"
    assert -1.0 <= first.sentiment_score <= 1.0


@pytest.mark.anyio
async def test_central_bank_rss_provider():
    provider = CentralBankRSSProvider()
    alerts = await provider.poll_all_central_banks()
    assert len(alerts) > 0
    assert any(a.provider.startswith("central_bank") for a in alerts)


@pytest.mark.anyio
async def test_newsdata_provider():
    provider = NewsDataFeedProvider(api_key="demo_key")
    articles = await provider.fetch_finance_headlines()
    assert len(articles) > 0
    assert articles[0].provider == "newsdata"


@pytest.mark.anyio
async def test_finnhub_news_provider():
    provider = FinnhubNewsProvider(api_key="demo_key")
    res = await provider.fetch_news_sentiment("BTC")
    assert "sentiment_score" in res
    assert "buzz_score" in res
    assert 0.0 <= res["bullish_percent"] <= 1.0


@pytest.mark.anyio
async def test_alpha_vantage_sentiment_provider():
    provider = AlphaVantageSentimentProvider(api_key="demo_key")
    articles = await provider.fetch_ticker_sentiment("SPY,QQQ")
    assert len(articles) > 0
    assert articles[0].provider == "alpha_vantage"
    assert -1.0 <= articles[0].sentiment_score <= 1.0


@pytest.mark.anyio
async def test_stockdata_sentiment_provider():
    provider = StockDataSentimentProvider(api_token="demo_token")
    articles = await provider.fetch_news_for_symbols("AAPL,SPY")
    assert len(articles) > 0
    assert articles[0].provider == "stockdata"


@pytest.mark.anyio
async def test_finage_news_provider():
    provider = FinageNewsProvider(api_key="demo_key")
    articles = await provider.fetch_news_feed("general")
    assert len(articles) > 0
    assert articles[0].provider == "finage"


@pytest.mark.anyio
async def test_cryptopanic_sentiment_provider():
    provider = CryptoPanicSentimentProvider(auth_token="demo_token")
    res = await provider.fetch_crypto_sentiment("BTC")
    assert "panic_index" in res
    assert 0.0 <= res["panic_index"] <= 1.0
    assert "sentiment_score" in res


@pytest.mark.anyio
async def test_china_market_news_provider():
    provider = ChinaMarketNewsProvider()
    res = await provider.fetch_china_market_sentiment("600519")
    assert "sentiment_score" in res
    assert res["news_count"] > 0


# -----------------------------------------------------------------------------
# 2. ECONOMIC CALENDAR & PRE-NEWS VOLATILITY HALT TESTS
# -----------------------------------------------------------------------------
def test_economic_calendar_pre_news_volatility_halt():
    cal = EconomicCalendarProvider(halt_window_min=2.0, widen_window_min=15.0)
    now = utc_now()

    # Event in 1.5 minutes (inside 2 min Pre-News Volatility Halt window)
    events = [
        {
            "event_id": "test_nfp_imminent",
            "title": "US Non-Farm Payrolls (NFP)",
            "currency": "USD",
            "impact": "HIGH",
            "event_time": (now + timedelta(minutes=1.5)).isoformat(),
        }
    ]

    res = cal.evaluate_calendar_risk(events, symbol="EUR/USD", current_time=now)
    assert res["action"] == "HALT_ENTRIES"
    assert res["is_halted"] is True
    assert res["max_position_multiplier"] == 0.0
    assert "PRE-NEWS VOLATILITY HALT" in res["reason"]

    # Event in 8 minutes (inside 15 min Spread Guard buffer)
    events_8m = [
        {
            "event_id": "test_cpi_buffer",
            "title": "US CPI Inflation",
            "currency": "USD",
            "impact": "HIGH",
            "event_time": (now + timedelta(minutes=8.0)).isoformat(),
        }
    ]
    res_buf = cal.evaluate_calendar_risk(events_8m, symbol="BTC/USDT", current_time=now)
    assert res_buf["action"] == "WIDEN_SPREADS"
    assert res_buf["is_halted"] is False
    assert res_buf["spread_multiplier"] >= 2.0
    assert res_buf["max_position_multiplier"] == 0.5


# -----------------------------------------------------------------------------
# 3. NEWS SENTIMENT ROUTER & REGIME RISK GATE TESTS
# -----------------------------------------------------------------------------
@pytest.mark.anyio
async def test_news_router_poll_all_feeds(news_router):
    result = await news_router.poll_all_news_feeds()
    assert result["status"] == "POLL_SUCCESS"
    assert result["articles_ingested"] >= 0

    score = news_router.get_aggregate_sentiment()
    assert isinstance(score, MacroSentimentScore)
    assert -1.0 <= score.aggregate_score <= 1.0


def test_regime_risk_gate_normal_conditions(news_router):
    gate = news_router.get_regime_risk_gate("BTC/USDT")
    assert gate.is_permitted is True
    assert gate.action == "NORMAL"
    assert gate.spread_multiplier == 1.0
    assert gate.max_position_multiplier == 1.0


def test_regime_risk_gate_red_folder_halt(news_router):
    now = utc_now()
    # Inject an impending FOMC rate hike 1 minute ahead
    event_1m = {
        "event_id": "imminent_fomc",
        "title": "FOMC Rate Decision",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=1)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    }
    news_router._cached_red_events.insert(0, event_1m)

    gate = news_router.get_regime_risk_gate("BTC/USDT", current_time=now)
    assert gate.is_permitted is False
    assert gate.action == "HALT_ENTRIES"
    assert gate.regime == "RED_FOLDER_HALT"
    assert gate.max_position_multiplier == 0.0


def test_regime_risk_gate_geopolitical_shock(news_router):
    news_router._latest_gdelt_tone = -5.8  # Extreme geopolitical conflict/crisis
    gate = news_router.get_regime_risk_gate("XAU/USD")
    assert gate.is_permitted is False
    assert gate.action == "PAUSE_MEAN_REVERSION"
    assert gate.regime == "RISK_OFF"


def test_regime_risk_gate_crypto_panic(news_router):
    news_router._latest_crypto_panic_index = 0.82  # Heavy community panic selling
    gate = news_router.get_regime_risk_gate("SOL/USDT")
    assert gate.action == "PAUSE_MEAN_REVERSION"
    assert gate.regime == "CRYPTO_PANIC"
    assert gate.spread_multiplier >= 2.0


# -----------------------------------------------------------------------------
# 4. PRE-TRADE RISK FIREWALL & DECISION UNIFIER INTEGRATION
# -----------------------------------------------------------------------------
def test_risk_manager_pre_news_firewall(repo, news_router):
    limits = RiskLimits()
    rm = RiskManager(repo=repo, limits=limits, news_router=news_router)

    now = utc_now()
    event_halt = {
        "event_id": "test_nfp_firewall",
        "title": "US Non-Farm Payrolls",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=1.5)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    }
    news_router._cached_red_events.insert(0, event_halt)

    sig = Signal(
        strategy_id="strat_news_halt",
        symbol="EUR/USD",
        side=OrderSide.BUY,
        desired_quantity=Decimal("1.0"),
        confidence=0.85,
    )
    port = Portfolio(cash_balances={"USD": Decimal("25000.00")}, positions={})

    decision = rm.evaluate_signal(sig, port, current_price=Decimal("1.0850"))
    assert decision.decision.value == "rejected"
    assert "Red-Folder" in decision.reason or "Macro Risk Gate" in decision.reason


def test_decision_unifier_macro_regime_protection(news_router):
    unifier = DecisionUnificationEngine(news_router=news_router)
    signals = [
        Signal(
            symbol="BTC/USDT",
            side=OrderSide.LONG,
            confidence=0.85,
            strategy_id="INSTITUTIONAL_MAKER",
            desired_quantity=Decimal("0.5"),
        )
    ]

    # Nominal conditions
    decisions = unifier.unify_signals(signals)
    assert len(decisions) == 1
    assert decisions[0].approved is True

    # Under active red-folder release
    now = utc_now()
    news_router._cached_red_events.insert(0, {
        "event_id": "veto_cpi",
        "title": "US CPI",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=1)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    })

    veto_decisions = unifier.unify_signals(signals)
    assert len(veto_decisions) == 1
    assert veto_decisions[0].approved is False
    assert "RED_FOLDER_VETO" in veto_decisions[0].rejection_reason
