"""
Unit Tests for Dynamic Rolling Correlation Calculator (DynamicCorrelationEngine).
Verifies:
1. Prevents hidden macro leverage: High correlation (|r| >= 0.65) merges symbols into DYN_CLUSTER_X.
2. Unlocks extra profit capacity: Low correlation (|r| < 0.65) isolates symbols into ISO_SYMBOL.
3. Inverse correlation detection: Negative correlations (e.g. EURUSD vs USDJPY, r = -0.84) merge via |r|.
4. Deriv synthetics PRNG independence: Remains isolated from crypto/forex (r ~ 0.0).
5. Live synchronization: Updates spec.correlation_bucket and open_positions inside CompoundingLadderRiskManager.
6. Execution gating: When dynamically clustered, combined open risk is strictly capped at max_bucket_heat (2.5%).
"""

import pytest
import numpy as np
from tango.risk.correlation_engine import DynamicCorrelationEngine
from tango.risk.compounding_risk_manager import (
    CompoundingLadderRiskManager,
    InstrumentSpec,
    OpenPosition,
    build_compounding_ladder,
)


def test_correlation_engine_initialization():
    engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)
    assert engine.window_minutes == 60
    assert engine.threshold == 0.65
    assert len(engine.price_history) == 0


def test_high_correlation_merges_into_dyn_cluster():
    """
    Crypto flash crash scenario: 1000PEPE, SOL, and BTC all drop together (r >= 0.85).
    Engine must merge them into a single DYN_CLUSTER.
    """
    rm = build_compounding_ladder()
    engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)

    # Generate 60 minutes of correlated price movements
    t = np.linspace(0, 1, 60)
    common_shock = np.sin(t * 3.14 * 2) * 0.05

    # Strongly correlated series
    p_pepe = 0.0125 * np.exp(np.cumsum(common_shock + np.random.normal(0, 0.001, 60)))
    p_sol = 160.0 * np.exp(np.cumsum(common_shock * 1.1 + np.random.normal(0, 0.001, 60)))
    p_btc = 67000.0 * np.exp(np.cumsum(common_shock * 0.9 + np.random.normal(0, 0.001, 60)))

    for i in range(60):
        engine.on_1m_bar_close("1000PEPEUSDT", float(p_pepe[i]))
        engine.on_1m_bar_close("SOLUSDT", float(p_sol[i]))
        engine.on_1m_bar_close("BTCUSDT", float(p_btc[i]))

    buckets = engine.update_risk_manager_buckets(rm, force=True)

    # All three should be in the same DYN_CLUSTER
    bucket_pepe = rm.specs["1000PEPEUSDT"].correlation_bucket
    bucket_sol = rm.specs["SOLUSDT"].correlation_bucket
    bucket_btc = rm.specs["BTCUSDT"].correlation_bucket

    assert "DYN_CLUSTER" in bucket_pepe
    assert bucket_pepe == bucket_sol == bucket_btc


def test_isolated_meme_breakout_splits_buckets():
    """
    Isolated meme breakout scenario: 1000PEPE pumps independently (r < 0.65 with SOL/BTC).
    Engine must split them into separate isolated buckets (ISO_1000PEPEUSDT, ISO_SOLUSDT).
    """
    rm = build_compounding_ladder()
    engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)

    # 1000PEPE has independent random walk; SOL and BTC have independent random walks
    np.random.seed(42)
    p_pepe = 0.0125 * np.exp(np.cumsum(np.random.normal(0, 0.01, 60)))
    p_sol = 160.0 * np.exp(np.cumsum(np.random.normal(0, 0.01, 60)))
    p_btc = 67000.0 * np.exp(np.cumsum(np.random.normal(0, 0.01, 60)))

    for i in range(60):
        engine.on_1m_bar_close("1000PEPEUSDT", float(p_pepe[i]))
        engine.on_1m_bar_close("SOLUSDT", float(p_sol[i]))
        engine.on_1m_bar_close("BTCUSDT", float(p_btc[i]))

    engine.update_risk_manager_buckets(rm, force=True)

    bucket_pepe = rm.specs["1000PEPEUSDT"].correlation_bucket
    bucket_sol = rm.specs["SOLUSDT"].correlation_bucket

    # Must be separate isolated buckets
    assert "ISO_" in bucket_pepe
    assert "ISO_" in bucket_sol
    assert bucket_pepe != bucket_sol


def test_inverse_correlation_detection_eur_vs_jpy():
    """
    USD Macro shock scenario: EURUSD spikes while USDJPY crashes (r = -0.85).
    Because |r| >= 0.65, engine must merge them into a single DYN_CLUSTER.
    """
    rm = build_compounding_ladder()
    engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)

    t = np.linspace(0, 1, 60)
    usd_macro = np.sin(t * 3.14) * 0.02
    p_eur = 1.0850 * np.exp(np.cumsum(usd_macro + np.random.normal(0, 0.0005, 60)))
    p_jpy = 152.00 * np.exp(np.cumsum(-usd_macro + np.random.normal(0, 0.0005, 60)))

    for i in range(60):
        engine.on_1m_bar_close("EURUSD", float(p_eur[i]))
        engine.on_1m_bar_close("USDJPY", float(p_jpy[i]))

    engine.update_risk_manager_buckets(rm, force=True)

    bucket_eur = rm.specs["EURUSD"].correlation_bucket
    bucket_jpy = rm.specs["USDJPY"].correlation_bucket

    assert "DYN_CLUSTER" in bucket_eur
    assert bucket_eur == bucket_jpy


def test_deriv_synthetics_remain_isolated_from_crypto():
    """
    Deriv Synthetics (STEP_INDEX) generated via PRNG have ~0.00 correlation with crypto perps.
    Engine must keep STEP_INDEX isolated.
    """
    rm = build_compounding_ladder()
    engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)

    np.random.seed(99)
    p_pepe = 0.0125 * np.exp(np.cumsum(np.random.normal(0, 0.01, 60)))
    p_step = 1000.0 * np.exp(np.cumsum(np.random.normal(0, 0.005, 60)))

    for i in range(60):
        engine.on_1m_bar_close("1000PEPEUSDT", float(p_pepe[i]))
        engine.on_1m_bar_close("STEP_INDEX", float(p_step[i]))

    engine.update_risk_manager_buckets(rm, force=True)

    assert "ISO_" in rm.specs["STEP_INDEX"].correlation_bucket
    assert rm.specs["STEP_INDEX"].correlation_bucket != rm.specs["1000PEPEUSDT"].correlation_bucket


def test_updates_open_positions_bucket_live():
    """
    When a correlation shift occurs, active open positions must be reassigned
    to the new dynamic cluster so subsequent risk checks evaluate the shared heat.
    """
    rm = build_compounding_ladder()
    rm.update_equity(100.0)  # Unlocks SOLUSDT

    # Register open position in 1000PEPEUSDT consuming $2.40 of the $2.50 max bucket risk
    rm.open_positions["1000PEPEUSDT"] = OpenPosition(
        symbol="1000PEPEUSDT",
        direction=1,
        qty=4000.0,
        entry_price=0.0125,
        stop_loss=0.0120,
        risk_dollars=2.40,
        correlation_bucket="ISO_1000PEPEUSDT",
    )

    engine = DynamicCorrelationEngine(window_minutes=60, correlation_threshold=0.65)

    # Feed correlated shock
    t = np.linspace(0, 1, 60)
    shock = np.sin(t * 3.14 * 2) * 0.04
    p_pepe = 0.0125 * np.exp(np.cumsum(shock))
    p_sol = 160.0 * np.exp(np.cumsum(shock * 1.2))

    for i in range(60):
        engine.on_1m_bar_close("1000PEPEUSDT", float(p_pepe[i]))
        engine.on_1m_bar_close("SOLUSDT", float(p_sol[i]))

    engine.update_risk_manager_buckets(rm, force=True)

    # Position bucket must now match spec bucket (DYN_CLUSTER_X)
    assert "DYN_CLUSTER" in rm.open_positions["1000PEPEUSDT"].correlation_bucket
    assert rm.open_positions["1000PEPEUSDT"].correlation_bucket == rm.specs["SOLUSDT"].correlation_bucket

    # Now attempt second trade in SOLUSDT:
    # Max bucket heat at $100 is $100 * 2.5% = $2.50.
    # 1000PEPEUSDT already consumes $2.40. Remaining bucket risk = $0.10.
    # At $5 min notional on SOL (0.04 qty) with $10 stop, min risk is $0.40 > $0.10.
    # It must be blocked by the shared dynamic cluster cap!
    approval_sol = rm.evaluate_trade(
        symbol="SOLUSDT",
        direction=1,
        entry_price=160.0,
        stop_loss=150.0,
    )
    assert approval_sol.approved is False
    assert "Heat cap hit" in approval_sol.reason or "safe cap" in approval_sol.reason
