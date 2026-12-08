"""
Unit tests for Automated CI/CD & Live Capital Promotion Pipeline.
Verifies the 5 strict release gates:
1. Commit Gate (C++ compiler optimization and sanitizer readiness).
2. Benchmark Regression Gate (p99 latency <= baseline * 1.10, zero hot-path mallocs).
3. Bit-Exact Replay Gate (5 canonical historical market regimes, zero breaches).
4. 24-Hour Live Shadow Canary (zero position drift, clean memory growth < 10MB).
5. Graduated Capital Ramp (10% -> 25% -> 100% capital sizing).
"""

import pytest
from decimal import Decimal
from tango.pipeline.cicd_release_pipeline import (
    BenchmarkRegressionGate,
    BitExactReplayGate,
    LiveShadowCanaryRunner,
    GraduatedCapitalRamp,
    CapitalRampTier,
)


def test_benchmark_regression_gate_p99_and_zero_alloc():
    gate = BenchmarkRegressionGate(baseline_p99_ns=120.0, max_regression_pct=10.0)

    # 1. Clean run
    profile = gate.run_benchmark()
    assert profile.passed_p99_gate is True
    assert profile.passed_zero_alloc_gate is True
    assert profile.heap_allocations_detected == 0
    assert profile.p50_latency_ns < profile.p99_latency_ns

    # 2. Regressed run (injected artificial high latency)
    regressed_lats = [25.0] * 900 + [250.0] * 100  # p99 = 250ns > 132ns ceiling
    failed_profile = gate.run_benchmark(sample_latencies_ns=regressed_lats)
    assert failed_profile.passed_p99_gate is False


def test_bit_exact_replay_five_canonical_regimes():
    replay_gate = BitExactReplayGate()
    result = replay_gate.replay_all_regimes()

    assert result["all_passed"] is True
    assert result["regimes_audited"] == 5

    details = result["details"]
    assert "QUIET_CHOP" in details
    assert "FLASH_CRASH" in details
    assert "FUNDING_SPIKE" in details
    assert "WEBSOCKET_DISCONNECT" in details
    assert "THIN_LIQUIDITY_OPEN" in details

    for regime_name, r in details.items():
        assert r["status"] == "PASSED"
        assert r["risk_breaches"] == 0
        assert r["bit_exact_match"] is True


def test_live_shadow_canary_drift_audit():
    canary = LiveShadowCanaryRunner()
    audit = canary.run_drift_audit(duration_hours=24.0, total_ticks=500_000)

    assert audit.passed_canary is True
    assert audit.matched_ticks == 500_000
    assert audit.max_position_drift == Decimal("0.000000")
    assert audit.unhedged_exposure_usd == Decimal("0.00")
    assert audit.memory_growth_mb < 10.0


def test_graduated_capital_ramp_progression():
    ramp = GraduatedCapitalRamp(strategy_id="strat_obi_scalper")

    # Initial state: Shadow Canary (0% real capital)
    assert ramp.current_tier == CapitalRampTier.TIER_0_SHADOW_CANARY
    assert ramp.capital_allocation_factor == 0.0

    # Step 1: Promote to Tier 1 Pilot (10% size)
    ok1, tier1, msg1 = ramp.evaluate_progression(
        trades_completed=0,
        realized_win_rate=0.0,
        avg_100ms_markout_bps=0.0,
        fee_adjusted_sharpe=0.0,
    )
    assert ok1 is True
    assert tier1 == CapitalRampTier.TIER_1_PILOT
    assert ramp.capital_allocation_factor == 0.10

    # Incomplete trades in Tier 1 -> blocked
    ok_block, _, _ = ramp.evaluate_progression(
        trades_completed=150,
        realized_win_rate=58.0,
        avg_100ms_markout_bps=1.2,
        fee_adjusted_sharpe=2.1,
    )
    assert ok_block is False

    # Step 2: Completed 200 trades with strong metrics -> Graduate to Tier 2 (25% size)
    ok2, tier2, msg2 = ramp.evaluate_progression(
        trades_completed=200,
        realized_win_rate=56.0,
        avg_100ms_markout_bps=1.1,
        fee_adjusted_sharpe=2.0,
    )
    assert ok2 is True
    assert tier2 == CapitalRampTier.TIER_2_EXPANDED
    assert ramp.capital_allocation_factor == 0.25

    # Step 3: Completed 500 trades in Tier 2 -> Graduate to Tier 3 Full Production (100% size)
    ok3, tier3, msg3 = ramp.evaluate_progression(
        trades_completed=500,
        realized_win_rate=55.5,
        avg_100ms_markout_bps=0.9,
        fee_adjusted_sharpe=1.85,
    )
    assert ok3 is True
    assert tier3 == CapitalRampTier.TIER_3_FULL_PRODUCTION
    assert ramp.capital_allocation_factor == 1.00
