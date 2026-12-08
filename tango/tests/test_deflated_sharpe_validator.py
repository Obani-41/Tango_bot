"""Unit tests for DeflatedSharpeValidator & CPCVValidator (Upgrade Package 4)."""

import pytest
from tango.backtest.deflated_sharpe_validator import (
    CPCVValidator,
    DeflatedSharpeValidator,
    compute_annualized_sharpe,
    compute_deflated_sharpe,
    compute_probabilistic_sharpe,
    compute_sample_moments,
    normal_cdf,
)


def test_normal_cdf():
    assert pytest.approx(normal_cdf(0.0), abs=1e-5) == 0.5
    assert pytest.approx(normal_cdf(1.96), abs=1e-2) == 0.975
    assert pytest.approx(normal_cdf(-1.96), abs=1e-2) == 0.025


def test_sample_moments():
    # Symmetric normal-like data
    data = [0.01, -0.01, 0.02, -0.02, 0.015, -0.015]
    mean, std, skew, kurt = compute_sample_moments(data)
    assert pytest.approx(mean, abs=1e-5) == 0.0
    assert std > 0.0
    assert abs(skew) < 0.5


def test_cpcv_splits_generation():
    validator = CPCVValidator(num_groups=5, test_groups_per_split=2, embargo_pct=0.02)
    splits = list(validator.generate_splits(total_samples=100))
    # 5 choose 2 = 10 combinations
    assert len(splits) == 10

    for split in splits:
        assert len(split.test_indices) == 40  # 2 groups of 20 = 40 samples
        assert len(split.train_indices) > 0
        # Ensure no intersection between train and test
        assert set(split.train_indices).isdisjoint(set(split.test_indices))
        # Ensure embargo indices are not in train
        assert set(split.train_indices).isdisjoint(set(split.embargoed_indices))


def test_deflated_sharpe_ratio():
    # If a strategy has Sharpe = 2.5 on 500 samples, but we tested 100 trials:
    dsr, expected_max_sr = compute_deflated_sharpe(
        estimated_sr=2.5,
        num_trials=100,
        num_samples=500,
        var_sharpe_trials=0.5,
        skewness=-0.2,
        kurtosis=3.5,
    )
    assert 0.0 <= dsr <= 1.0
    assert expected_max_sr > 0.0


def test_validator_audit():
    validator = DeflatedSharpeValidator(num_trials=50, min_dsr_threshold=0.80)
    # Generate positive returns
    returns = [0.002 + (i % 3) * 0.0005 for i in range(200)]
    report = validator.audit_backtest(returns)

    assert report.sample_size == 200
    assert report.sharpe_raw > 0.0
    assert report.psr >= 0.5
    assert not report.is_overfit
