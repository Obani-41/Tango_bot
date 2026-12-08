"""
Package 31 Test Suite: Quantitative Signal Integrity & Adversarial Robustness
Verifies:
1. Lookahead Bias & Wire Delay Leakage Elimination via strictly local C++ receipt timestamps (recv_tsc).
2. Non-Stationarity & Tick-Size Regime Adaptation (spread in bps & queue depth multiples).
3. Adversarial Trade-Tape Wash & Outlier Print Filtering (protecting volatility estimators).
4. Parameter Sensitivity & Monte Carlo Perturbation (+/-15% hypercube Sharpe degradation < 20%).
5. Native C++23 verification binary execution.
"""

import subprocess
import pytest
from tango.core.fast_core import (
    SignalTimestampPipelineWrapper,
    RegimeAdaptiveMicrostructureEngineWrapper,
    AdversarialTradeTapeFilterWrapper,
    fast_audit_parameter_perturbation,
)


def test_lookahead_bias_and_wire_delay_leakage():
    """Verify that events arriving over the wire after query time are strictly excluded,

    preventing lookahead bias / negative wire latency assumptions.
    """
    pipeline = SignalTimestampPipelineWrapper(window_ns=1_000_000_000)

    # Event 1: E = 100ms, recv_tsc = 105ms (5ms wire latency)
    pipeline.ingest(
        exchange_ts_ns=100_000_000,
        recv_tsc_ns=105_000_000,
        price=95_000.0,
        qty=1.0,
        side=1,
    )

    # Event 2: E = 145ms, recv_tsc = 155ms (10ms wire latency)
    pipeline.ingest(
        exchange_ts_ns=145_000_000,
        recv_tsc_ns=155_000_000,
        price=95_010.0,
        qty=2.0,
        side=1,
    )

    # Event 3: E = 195ms, recv_tsc = 210ms (15ms wire latency)
    pipeline.ingest(
        exchange_ts_ns=195_000_000,
        recv_tsc_ns=210_000_000,
        price=95_050.0,
        qty=5.0,
        side=1,
    )

    # Audit query at local time T_q = 200ms
    query_t = 200_000_000
    st3 = pipeline.audit_event(
        event_exchange_ts_ns=195_000_000,
        event_recv_tsc_ns=210_000_000,
        query_local_recv_ns=query_t,
    )
    # Status 1 is REJECTED_LOOKAHEAD_WIRE_DELAY
    assert st3 == 1, f"Expected REJECTED_LOOKAHEAD_WIRE_DELAY (1), got {st3}"

    # Compute rolling indicators at T_q = 200ms
    metrics = pipeline.compute_rolling(query_local_recv_ns=query_t)
    assert metrics["sample_count"] == 2, f"Expected 2 samples, got {metrics['sample_count']}"
    assert abs(metrics["total_volume"] - 3.0) < 1e-6
    expected_vwap = (1.0 * 95000.0 + 2.0 * 95010.0) / 3.0
    assert abs(metrics["vwap"] - expected_vwap) < 1e-4
    assert abs(metrics["cvd"] - 3.0) < 1e-6


def test_tick_size_regime_adaptation_and_normalization():
    """Verify that when an exchange alters tickSize, normalized spread in bps remains invariant

    and queue depth is scaled by average trade size multiples.
    """
    engine = RegimeAdaptiveMicrostructureEngineWrapper(
        initial_tick_size=0.10, initial_step_size=0.001, ewma_alpha=0.10
    )
    engine.record_trade(0.5)
    engine.record_trade(1.5)  # Avg trade size ~ 1.0

    best_bid = 94_999.0
    best_ask = 95_001.0  # $2.00 spread, $95,000 mid
    bid_qty = 5.0
    ask_qty = 5.0

    m1 = engine.evaluate(best_bid, best_ask, bid_qty, ask_qty)
    assert m1["regime_version"] == 1
    spread_bps_1 = m1["spread_bps"]
    assert spread_bps_1 > 0.0

    # Exchange initiates 10x tick size split (0.10 -> 0.01)
    engine.update_tick_size(0.01, 0.0001)
    m2 = engine.evaluate(best_bid, best_ask, bid_qty, ask_qty)

    assert m2["regime_version"] == 2
    # Spread in bps must be mathematically identical
    assert abs(m1["spread_bps"] - m2["spread_bps"]) < 1e-5
    # Normalized depth ratio must reflect multiples of trade size
    assert m2["normalized_depth_ratio"] > 0.0


def test_adversarial_trade_tape_filtering():
    """Verify adversarial filters intercept outlier prints, wash trades, and flash spoof cancellations."""
    tape = AdversarialTradeTapeFilterWrapper(outlier_band_bps=50.0, wash_window_ns=50_000)
    tape.update_bbo(95_000.0, 95_002.0)

    # 1. Valid trade
    r1 = tape.ingest_trade(trade_id=1, price=95_001.0, qty=0.5, side=1, ts_ns=1_000_000)
    assert r1 == 0  # VALID_PRINT

    # 2. Outlier print at $89,000 (well outside 50 bps of BBO)
    r2 = tape.ingest_trade(trade_id=2, price=89_000.0, qty=2.0, side=-1, ts_ns=1_001_000)
    assert r2 == 1  # REJECT_ANOMALOUS_OUTLIER

    # 3. Wash trade: Buy 1.0 @ $95,001 followed 10us later by Sell 1.0 @ $95,001
    r3 = tape.ingest_trade(trade_id=3, price=95_001.0, qty=1.0, side=1, ts_ns=2_000_000)
    assert r3 == 0
    r4 = tape.ingest_trade(trade_id=4, price=95_001.0, qty=1.0, side=-1, ts_ns=2_000_010)
    assert r4 == 2  # REJECT_WASH_SELF_TRADE

    # 4. Flash spoof cancel: 500us lifetime, 0 fill
    r5 = tape.evaluate_cancel(insert_ts_ns=3_000_000, cancel_ts_ns=3_000_500, fill_qty=0.0)
    assert r5 == 3  # REJECT_FLASH_SPOOF_FLICKER

    metrics = tape.get_metrics()
    assert metrics["clean_trades_count"] == 2
    assert metrics["filtered_outliers_count"] == 1
    assert metrics["filtered_wash_count"] == 1
    assert metrics["filtered_spoof_count"] == 1


def test_parameter_sensitivity_and_monte_carlo_plateau():
    """Verify that perturbing core strategy parameters by +/-15% degrades Sharpe ratio by < 20%."""
    res = fast_audit_parameter_perturbation(
        entry_z_score=2.0,
        hold_timeout_sec=3.0,
        obi_threshold=0.60,
        perturbation_range=0.15,
        baseline_sharpe=3.25,
    )

    assert res["is_robust_plateau"] is True
    assert res["max_degradation_pct"] < 20.0
    assert res["total_scenarios_tested"] >= 60
    assert res["min_perturbed_sharpe"] > 2.50


def test_native_signal_integrity_binary():
    """Verify execution of the native C++23 test binary."""
    proc = subprocess.run(
        ["./tango/cpp/test_signal_integrity_robustness"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    assert "ALL SIGNAL INTEGRITY & ADVERSARIAL ROBUSTNESS CHECKS PASSED" in proc.stdout
