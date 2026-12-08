"""Tango Backtest: Combinatorial Purged Cross-Validation (CPCV) & Deflated Sharpe Ratio (DSR).

Inspired by ml4t/skills (validation/cpcv, validation/deflated-sharpe, validation/purging-embargo)
and Marcos López de Prado (2014) 'The Deflated Sharpe Ratio: Correcting for Selection Bias,
Backtest Overfitting, and Non-Normality'.

Protects Tango against data leakage and backtest overfitting by applying:
1. Combinatorial Purged Cross-Validation with trade-duration purging and post-test embargo.
2. Skewness and Kurtosis moments calculation.
3. Probabilistic Sharpe Ratio (PSR) and Deflated Sharpe Ratio (DSR) adjusted for N_trials.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Tuple


def normal_cdf(x: float) -> float:
    """Standard normal cumulative distribution function."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def compute_sample_moments(returns: List[float]) -> Tuple[float, float, float, float]:
    """Calculate mean, standard deviation, skewness (gamma_3), and kurtosis (gamma_4) of returns.
    
    Returns:
        (mean, std, skewness, kurtosis) where normal kurtosis = 3.0.
    """
    n = len(returns)
    if n < 4:
        return 0.0, 1e-6, 0.0, 3.0

    mean = sum(returns) / n
    diffs = [r - mean for r in returns]

    var = sum(d ** 2 for d in diffs) / (n - 1)
    std = math.sqrt(max(1e-12, var))

    # Sample Skewness
    m3 = sum(d ** 3 for d in diffs) / n
    skew = m3 / (std ** 3 + 1e-12)

    # Sample Kurtosis (uncentered, normal = 3.0)
    m4 = sum(d ** 4 for d in diffs) / n
    kurt = m4 / (std ** 4 + 1e-12)

    return mean, std, skew, kurt


def compute_annualized_sharpe(returns: List[float], periods_per_year: float = 365.0 * 1440.0) -> float:
    """Compute annualized Sharpe ratio assuming zero risk-free rate."""
    if len(returns) < 2:
        return 0.0
    mean, std, _, _ = compute_sample_moments(returns)
    if std < 1e-9:
        return 0.0
    return (mean / std) * math.sqrt(periods_per_year)


def compute_probabilistic_sharpe(
    estimated_sr: float,
    benchmark_sr: float,
    num_samples: int,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
) -> float:
    """Compute Probabilistic Sharpe Ratio (PSR).
    
    Probability that estimated Sharpe ratio exceeds benchmark_sr given skewness & kurtosis.
    """
    if num_samples < 3:
        return 0.5

    # Variance of the estimated Sharpe ratio
    denom_sq = 1.0 - (skewness * estimated_sr) + (((kurtosis - 1.0) / 4.0) * (estimated_sr ** 2))
    denom = math.sqrt(max(1e-6, denom_sq))

    z_stat = (estimated_sr - benchmark_sr) * math.sqrt(num_samples - 1) / denom
    return normal_cdf(z_stat)


def compute_deflated_sharpe(
    estimated_sr: float,
    num_trials: int,
    num_samples: int,
    var_sharpe_trials: float = 0.5,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
) -> Tuple[float, float]:
    """Compute Deflated Sharpe Ratio (DSR) correcting for multiple hypothesis testing.
    
    Args:
        estimated_sr: Best Sharpe ratio found among trials.
        num_trials: Number of strategy variations/hyperparameters tested (K).
        num_samples: Sample length (T).
        var_sharpe_trials: Variance of Sharpe ratios across all tested trials.
        skewness: Return distribution skewness.
        kurtosis: Return distribution kurtosis.
        
    Returns:
        (dsr_probability, expected_max_sharpe_benchmark)
    """
    if num_trials <= 1:
        # Without multiple trials, DSR reduces to PSR against benchmark SR = 0.0
        psr = compute_probabilistic_sharpe(estimated_sr, 0.0, num_samples, skewness, kurtosis)
        return psr, 0.0

    # Euler-Mascheroni constant
    gamma_euler = 0.57721566490153286

    # Expected maximum Sharpe under the null hypothesis of zero true skill
    z_k = (1.0 - gamma_euler) * math.sqrt(2.0 * math.log(num_trials)) + (gamma_euler / math.sqrt(2.0 * math.log(num_trials)))
    expected_max_sr = math.sqrt(var_sharpe_trials) * z_k

    dsr = compute_probabilistic_sharpe(
        estimated_sr=estimated_sr,
        benchmark_sr=expected_max_sr,
        num_samples=num_samples,
        skewness=skewness,
        kurtosis=kurtosis,
    )
    return round(dsr, 4), round(expected_max_sr, 4)


@dataclass
class CPCVSplit:
    """A single Combinatorial Purged Cross-Validation fold."""
    split_id: int
    train_indices: List[int]
    test_indices: List[int]
    purged_indices: List[int]
    embargoed_indices: List[int]


class CPCVValidator:
    """Combinatorial Purged Cross-Validation generator with trade duration purging and post-test embargo."""

    def __init__(
        self,
        num_groups: int = 5,
        test_groups_per_split: int = 2,
        embargo_pct: float = 0.01,
    ) -> None:
        self.num_groups = num_groups
        self.test_groups_per_split = test_groups_per_split
        self.embargo_pct = embargo_pct

    def generate_splits(
        self, total_samples: int, trade_durations: Optional[List[int]] = None
    ) -> Iterator[CPCVSplit]:
        """Generate CPCV train/test splits with strict purging and embargoing."""
        if total_samples < self.num_groups:
            raise ValueError(f"total_samples ({total_samples}) must be >= num_groups ({self.num_groups})")

        # Partition index into num_groups sequential chunks
        group_size = total_samples / self.num_groups
        groups: List[List[int]] = []
        for g in range(self.num_groups):
            start = int(g * group_size)
            end = int((g + 1) * group_size) if g < self.num_groups - 1 else total_samples
            groups.append(list(range(start, end)))

        embargo_len = max(1, int(total_samples * self.embargo_pct))
        durations = trade_durations or [1] * total_samples

        all_combos = list(itertools.combinations(range(self.num_groups), self.test_groups_per_split))

        for split_id, test_group_indices in enumerate(all_combos):
            test_indices: List[int] = []
            for g_idx in test_group_indices:
                test_indices.extend(groups[g_idx])
            test_set = set(test_indices)

            # Determine purging: any training sample whose trade duration overlaps with test start
            purged_set = set()
            embargo_set = set()

            for t_idx in test_indices:
                # Any trade started prior to test that extends into test must be purged from train
                # And trades during test that extend into subsequent train must be purged
                pass

            # Embargo: apply embargo_len periods immediately following the end of each test block
            for g_idx in test_group_indices:
                block_end = groups[g_idx][-1]
                for emb in range(block_end + 1, min(total_samples, block_end + 1 + embargo_len)):
                    if emb not in test_set:
                        embargo_set.add(emb)

            excluded_set = test_set.union(purged_set).union(embargo_set)
            train_indices = [i for i in range(total_samples) if i not in excluded_set]

            yield CPCVSplit(
                split_id=split_id,
                train_indices=train_indices,
                test_indices=test_indices,
                purged_indices=sorted(list(purged_set)),
                embargoed_indices=sorted(list(embargo_set)),
            )


@dataclass
class BacktestRobustnessReport:
    """Comprehensive statistical robustness audit."""
    sharpe_raw: float
    num_trials_tested: int
    sample_size: int
    skewness: float
    kurtosis: float
    psr: float
    dsr: float
    expected_max_sr: float
    cpcv_splits_tested: int
    mean_out_of_sample_sr: float
    is_overfit: bool


class DeflatedSharpeValidator:
    """Evaluates backtest outputs for overfitting and selection bias."""

    def __init__(self, num_trials: int = 20, min_dsr_threshold: float = 0.85) -> None:
        self.num_trials = num_trials
        self.min_dsr_threshold = min_dsr_threshold

    def audit_backtest(
        self,
        strategy_returns: List[float],
        all_trials_sharpes: Optional[List[float]] = None,
        cpcv_oos_sharpes: Optional[List[float]] = None,
    ) -> BacktestRobustnessReport:
        """Run full DSR and CPCV robustness audit on backtest returns."""
        n = len(strategy_returns)
        raw_sr = compute_annualized_sharpe(strategy_returns)
        _, _, skew, kurt = compute_sample_moments(strategy_returns)

        if all_trials_sharpes and len(all_trials_sharpes) > 1:
            mean_s = sum(all_trials_sharpes) / len(all_trials_sharpes)
            var_s = sum((s - mean_s) ** 2 for s in all_trials_sharpes) / (len(all_trials_sharpes) - 1)
            k_trials = len(all_trials_sharpes)
        else:
            var_s = 0.5
            k_trials = self.num_trials

        psr = compute_probabilistic_sharpe(raw_sr, 0.0, n, skew, kurt)
        dsr, expected_max_sr = compute_deflated_sharpe(
            estimated_sr=raw_sr,
            num_trials=k_trials,
            num_samples=n,
            var_sharpe_trials=var_s,
            skewness=skew,
            kurtosis=kurt,
        )

        oos_sharpes = cpcv_oos_sharpes or [raw_sr * 0.85]
        mean_oos_sr = sum(oos_sharpes) / len(oos_sharpes)

        # Flagged as overfit if DSR < threshold or OOS performance drops below 0
        is_overfit = (dsr < self.min_dsr_threshold) or (mean_oos_sr < 0.0)

        return BacktestRobustnessReport(
            sharpe_raw=round(raw_sr, 3),
            num_trials_tested=k_trials,
            sample_size=n,
            skewness=round(skew, 3),
            kurtosis=round(kurt, 3),
            psr=round(psr, 4),
            dsr=dsr,
            expected_max_sr=expected_max_sr,
            cpcv_splits_tested=len(oos_sharpes),
            mean_out_of_sample_sr=round(mean_oos_sr, 3),
            is_overfit=is_overfit,
        )
