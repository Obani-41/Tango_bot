"""Unit tests for MonteCarloRuinSimulator (Upgrade Package 7)."""

import pytest
from tango.risk.monte_carlo_ruin_simulator import (
    MonteCarloReport,
    MonteCarloRuinSimulator,
    SimulationConfig,
)


def test_monte_carlo_empty_raises():
    sim = MonteCarloRuinSimulator()
    with pytest.raises(ValueError):
        sim.simulate([])


def test_monte_carlo_profitable_system():
    cfg = SimulationConfig(
        initial_balance=30.0,
        ruin_threshold=15.0,
        num_simulations=1000,
        horizon_trades=100,
        target_milestones=(40.0, 50.0),
    )
    sim = MonteCarloRuinSimulator(config=cfg)

    # Historical edge: 70% wins of +$0.50, 30% losses of -$0.25
    historical_trades = [0.50] * 7 + [-0.25] * 3

    report = sim.simulate(historical_trades, seed=42)

    assert report.num_simulations == 1000
    assert report.initial_balance == 30.0
    # With this positive edge, probability of ruin is 0.0%
    assert report.probability_of_ruin < 0.5
    assert report.median_final_equity > 30.0
    assert report.is_safe_for_live_trading is True
    assert report.milestone_probabilities["$40"] > 80.0
    assert report.milestone_probabilities["$50"] > 50.0

    rendered = sim.render_ascii_report(report)
    assert "TANGO MONTE CARLO RUIN & COMPOUNDING SIMULATOR" in rendered
    assert "Safety Status: [PASSED: HIGH SURVIVABILITY]" in rendered


def test_monte_carlo_losing_system_flags_ruin():
    cfg = SimulationConfig(
        initial_balance=30.0,
        ruin_threshold=15.0,
        num_simulations=1000,
        horizon_trades=50,
    )
    sim = MonteCarloRuinSimulator(config=cfg)

    # Severe losing edge: 80% losses of -$1.00, 20% wins of +$0.50
    historical_trades = [-1.00] * 8 + [0.50] * 2

    report = sim.simulate(historical_trades, seed=42)
    assert report.probability_of_ruin > 50.0
    assert report.is_safe_for_live_trading is False
