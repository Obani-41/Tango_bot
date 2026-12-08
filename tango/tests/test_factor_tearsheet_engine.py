"""Unit tests for FactorTearsheetEngine (Upgrade Package 1)."""

import math
import pytest
from tango.analytics.factor_tearsheet_engine import (
    FactorTearsheetEngine,
    compute_spearman_rank_ic,
    _rank,
)


def test_rank_function():
    # Basic ranking
    assert _rank([10.0, 20.0, 30.0]) == [1.0, 2.0, 3.0]
    # Tied ranking
    assert _rank([10.0, 20.0, 20.0, 40.0]) == [1.0, 2.5, 2.5, 4.0]
    # Empty
    assert _rank([]) == []


def test_spearman_rank_ic():
    # Perfect positive correlation
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    y = [10.0, 20.0, 30.0, 40.0, 50.0]
    ic = compute_spearman_rank_ic(x, y)
    assert math.isclose(ic, 1.0, abs_tol=1e-5)

    # Perfect negative correlation
    y_rev = [50.0, 40.0, 30.0, 20.0, 10.0]
    ic_neg = compute_spearman_rank_ic(x, y_rev)
    assert math.isclose(ic_neg, -1.0, abs_tol=1e-5)

    # Identical values
    flat = [5.0, 5.0, 5.0, 5.0]
    assert compute_spearman_rank_ic(flat, y[:4]) == 0.0


def test_factor_tearsheet_engine():
    engine = FactorTearsheetEngine(factor_name="OBI_Alpha", default_horizon="1p")
    assert engine.count == 0

    # Add 40 synthetic observations with positive predictive edge
    for i in range(40):
        factor_score = float(i)
        forward_ret = (i * 0.0001) + ((i % 3) * 0.00002)
        engine.record_observation(
            timestamp_ns=1000000 * i,
            factor_score=factor_score,
            forward_returns={"1p": forward_ret, "5p": forward_ret * 2.0},
        )

    assert engine.count == 40

    rolling_ics = engine.compute_rolling_ic(window=10, horizon="1p")
    assert len(rolling_ics) > 0
    assert all(ic > 0.8 for ic in rolling_ics)

    # Quantile spread
    q_returns, spread, is_monotonic = engine.compute_quantile_spread(num_quantiles=4, horizon="1p")
    assert len(q_returns) == 4
    assert spread > 0.0
    assert is_monotonic is True

    # Tearsheet generation
    res = engine.generate_tearsheet(horizon="1p", window=15, num_quantiles=4)
    assert res.factor_name == "OBI_Alpha"
    assert res.mean_ic > 0.8
    assert res.is_statistically_significant is True
    assert res.t_stat > 2.0
    assert res.p_value < 0.05

    # Ascii report
    report = engine.render_ascii_tearsheet(res)
    assert "TANGO QUANT ALPHA FACTOR TEARSHEET" in report
    assert "OBI_Alpha" in report
    assert "PASS: ALPHA EDGE DETECTED" in report


def test_factor_tearsheet_empty_and_edge_cases():
    engine = FactorTearsheetEngine("EmptyFactor")
    res = engine.generate_tearsheet()
    assert res.sample_size == 0
    assert res.mean_ic == 0.0
    assert not res.is_statistically_significant

    engine.clear()
    assert engine.count == 0
