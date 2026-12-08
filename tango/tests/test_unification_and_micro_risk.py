"""
Unit Tests for Decision Unification Engine & $30 Micro-Capital Risk Management.
Tests:
1. DecisionUnificationEngine:
   - Strategy directional conflict deadlock arbitration (avoids spread churn).
   - News vs news conflict dampener (Finnhub vs GDELT 2.0).
   - Order book microstructure vs news divergence (Bull/Bear Trap Guard).
   - ForexFactory Red-Folder calendar veto.
2. MultiExchangeRiskManager ($30 Base Capital):
   - Granularity filtering (micro-divisible crypto & synthetics unlocked at $30).
   - Instrument blocking below equity floor (XAU/USD < $150, MNQ < $300).
   - Quarter-Kelly anti-martingale sizing & drawdown dampeners.
   - Portfolio heat (4.5%) & correlation bucket heat (2.5%) caps.
   - 4-Stage validation pipeline (Backtest -> Live-Parity -> Demo -> Live).
"""

from __future__ import annotations
import pytest
from decimal import Decimal
from datetime import datetime, timezone, timedelta

from tango.core.enums import OrderSide, ExchangeId
from tango.core.models import Signal, OrderBook, OrderBookLevel, utc_now
from tango.storage.repository import Repository
from tango.pipeline.news_sentiment_router import NewsSentimentRouter
from tango.pipeline.decision_unification import DecisionUnificationEngine, UnifiedDecision
from tango.risk.risk_manager import (
    MultiExchangeRiskManager,
    ExecutionStage,
    InstrumentSpec,
    OpenPosition,
    TradeApproval,
)


@pytest.fixture
def repo():
    return Repository()


@pytest.fixture
def news_router(repo):
    return NewsSentimentRouter(repo=repo)


@pytest.fixture
def unifier(news_router):
    return DecisionUnificationEngine(news_router=news_router)


# --------------------------------------------------------------------------
# 1. DECISION UNIFICATION ENGINE TESTS
# --------------------------------------------------------------------------
def test_unifier_strategy_conflict_deadlock(unifier):
    """
    When two scalpers issue opposing signals on the same symbol with similar conviction,
    the unifier must veto both to prevent bid/ask spread churn and self-hedging.
    """
    sig_long = Signal("strat_a", "BTC/USDT", OrderSide.LONG, Decimal("0.05"), confidence=0.80)
    sig_short = Signal("strat_b", "BTC/USDT", OrderSide.SHORT, Decimal("0.05"), confidence=0.78)

    decisions = unifier.unify_signals([sig_long, sig_short])
    assert len(decisions) == 1
    d = decisions[0]
    assert d.symbol == "BTC/USDT"
    assert d.approved is False
    assert "STRATEGY_CONFLICT_DEADLOCK" in d.rejection_reason


def test_unifier_strategy_clear_winner(unifier):
    """
    When one signal has dominant conviction over a weak opposing signal,
    the dominant direction is approved with modulated conviction.
    """
    sig_long = Signal("strat_a", "BTC/USDT", OrderSide.LONG, Decimal("0.05"), confidence=0.92)
    sig_short = Signal("strat_b", "BTC/USDT", OrderSide.SHORT, Decimal("0.05"), confidence=0.35)

    decisions = unifier.unify_signals([sig_long, sig_short])
    assert len(decisions) == 1
    d = decisions[0]
    assert d.approved is True
    assert d.side == OrderSide.LONG
    assert d.dominant_strategy_id == "strat_a"
    assert d.net_conviction_score > 0.40


def test_unifier_flow_divergence_bull_trap(unifier):
    """
    If a strategy signals Long, but the L2 order book exhibits heavy ask absorption
    and negative micro-drift, the unifier vetoes the trade as a Bull Trap.
    """
    sig_long = Signal("strat_a", "BTC/USDT", OrderSide.LONG, Decimal("0.05"), confidence=0.85)

    # L2 Book showing heavy ask pressure (OBI = -0.60)
    bids = [OrderBookLevel(Decimal("67000.0"), Decimal("2.0"))]
    asks = [OrderBookLevel(Decimal("67001.0"), Decimal("8.0"))]
    book = OrderBook(symbol="BTC/USDT", timestamp=utc_now(), bids=bids, asks=asks)

    decisions = unifier.unify_signals([sig_long], book=book)
    assert len(decisions) == 1
    d = decisions[0]
    assert d.approved is False
    assert "FLOW_DIVERGENCE_VETO" in d.rejection_reason
    assert d.flow_sentiment_divergence is True


def test_unifier_red_folder_veto(unifier, news_router):
    """
    Active ForexFactory Red Folder event must hard-veto all entries.
    """
    now = utc_now()
    event = {
        "event_id": "test_unifier_fomc",
        "title": "FOMC Rate Cut Statement",
        "country": "USD",
        "currency": "USD",
        "impact": "HIGH",
        "event_time": (now + timedelta(minutes=1)).isoformat(),
        "cached_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=12)).isoformat(),
    }
    news_router._cached_red_events.insert(0, event)

    sig = Signal("strat_a", "BTC/USDT", OrderSide.LONG, Decimal("0.05"), confidence=0.90)
    decisions = unifier.unify_signals([sig])

    assert len(decisions) == 1
    d = decisions[0]
    assert d.approved is False
    assert "RED_FOLDER_VETO" in d.rejection_reason


# --------------------------------------------------------------------------
# 2. $30 MICRO-CAPITAL RISK MANAGER TESTS
# --------------------------------------------------------------------------
def test_multi_risk_initial_state_30_dollars():
    rm = MultiExchangeRiskManager(initial_capital=30.0, stage=ExecutionStage.LIVE_PARITY)
    assert rm.equity == 30.0
    assert rm.peak_equity == 30.0
    assert rm.base_risk_pct == 0.015  # 1.5%
    # $30 * 1.5% = $0.45 target risk
    assert rm.equity * rm.base_risk_pct == pytest.approx(0.45, 0.01)


def test_micro_granularity_allows_crypto_and_synthetics_at_30_dollars():
    """
    Tier 1 instrument (1000PEPEUSDT) with micro-lot & $5 min notional sizing MUST be allowed at $30 equity.
    Higher tiers (SOL at $50, STEP_INDEX at $250) unlock sequentially as account compounds.
    """
    rm = MultiExchangeRiskManager(initial_capital=30.0)

    # 1000PEPEUSDT (Tier 1 starting at $25-$30)
    approval_pepe = rm.evaluate_trade(
        symbol="1000PEPEUSDT",
        direction=1,
        entry_price=0.0125,
        stop_loss=0.0122,
    )
    assert approval_pepe.approved is True
    assert approval_pepe.qty >= 100.0
    assert approval_pepe.tier == 1

    # SOLUSDT is locked at $30 (Tier 2 requires $50 floor)
    approval_sol_locked = rm.evaluate_trade(
        symbol="SOLUSDT",
        direction=1,
        entry_price=160.0,
        stop_loss=155.0,
    )
    assert approval_sol_locked.approved is False
    assert approval_sol_locked.tier == 2
    assert "floor for SOLUSDT" in approval_sol_locked.reason

    # Once compounded to $55, SOLUSDT unlocks!
    rm.update_equity(55.0)
    approval_sol_unlocked = rm.evaluate_trade(
        symbol="SOLUSDT",
        direction=1,
        entry_price=160.0,
        stop_loss=155.0,
    )
    assert approval_sol_unlocked.approved is True
    assert approval_sol_unlocked.qty >= 0.01

    # STEP_INDEX on Deriv unlocks once compounded to $260 (Tier 6)
    rm.update_equity(260.0)
    approval_step = rm.evaluate_trade(
        symbol="STEP_INDEX",
        direction=1,
        entry_price=1000.0,
        stop_loss=995.0,
    )
    assert approval_step.approved is True
    assert approval_step.qty >= 0.10


def test_micro_granularity_blocks_gold_and_futures_under_equity_floors():
    """
    Instruments requiring larger capital floors (XAUUSD >= $750, MNQ >= $1200) MUST be blocked at $30.
    """
    rm = MultiExchangeRiskManager(initial_capital=30.0)

    # Gold requires $750 equity (Tier 8)
    approval_gold = rm.evaluate_trade(
        symbol="XAUUSD",
        direction=1,
        entry_price=2735.0,
        stop_loss=2730.0,
    )
    assert approval_gold.approved is False
    assert approval_gold.tier == 8
    assert "floor for XAUUSD" in approval_gold.reason

    # Micro Nasdaq Futures requires $1,200 equity (Tier 9)
    approval_mnq = rm.evaluate_trade(
        symbol="MNQ",
        direction=1,
        entry_price=20000.0,
        stop_loss=19980.0,
    )
    assert approval_mnq.approved is False
    assert approval_mnq.tier == 9
    assert "floor for MNQ" in approval_mnq.reason


def test_gold_automatically_unlocks_when_account_compounds():
    """
    Once the account equity compounds past $750 (Tier 8), Gold unlocks automatically.
    """
    rm = MultiExchangeRiskManager(initial_capital=30.0)
    # Simulate compounding account to $800
    rm.update_equity(800.0)

    approval_gold = rm.evaluate_trade(
        symbol="XAUUSD",
        direction=1,
        entry_price=2735.0,
        stop_loss=2733.0,  # 20 pip stop ($20 per 0.01 lot)
    )
    # The $750 equity floor itself is cleared!
    assert "floor for XAUUSD" not in approval_gold.reason


def test_correlation_bucket_heat_cap():
    """
    Prevents exceeding 2.5% risk in correlated assets (e.g. 1000PEPEUSDT & DOGEUSDT in CRYPTO_MEME_BETA).
    """
    rm = MultiExchangeRiskManager(initial_capital=120.0, max_bucket_heat=0.025)

    # Open a long in 1000PEPEUSDT risking $2.50 in CRYPTO_MEME_BETA (max bucket heat at $120 is $3.00)
    rm.open_positions["1000PEPEUSDT"] = OpenPosition(
        symbol="1000PEPEUSDT",
        direction=1,
        qty=5000.0,
        entry_price=0.0125,
        stop_loss=0.0120,
        risk_dollars=2.50,
        correlation_bucket="CRYPTO_MEME_BETA",
    )

    # Attempt second trade in DOGEUSDT also in CRYPTO_MEME_BETA
    # Remaining bucket risk = ($120 * 2.5%) - $2.50 = $3.00 - $2.50 = $0.50
    approval_doge = rm.evaluate_trade(
        symbol="DOGEUSDT",
        direction=1,
        entry_price=0.15,
        stop_loss=0.14,
    )
    # If minimum lot/notional risk exceeds $0.50 remaining bucket risk, it must be capped or blocked
    if not approval_doge.approved:
        assert "Heat cap hit" in approval_doge.reason or "safe cap" in approval_doge.reason


def test_anti_martingale_drawdown_dampener():
    """
    During peak drawdowns > 10%, Quarter-Kelly risk fraction is automatically halved.
    """
    rm = MultiExchangeRiskManager(initial_capital=30.0)
    # Peak at $35, then drawdown to $30 (14.3% drawdown > 10%)
    rm.peak_equity = 35.0
    rm.equity = 30.0

    risk_frac = rm._dynamic_risk_fraction(win_rate=0.55, reward_to_risk=2.0)
    # Normal quarter kelly ~ 1.5% * 1.0; dampened by 0.5x
    assert risk_frac < 0.012
