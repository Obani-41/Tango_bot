"""Tango Analytics: Real-Time Factor Tearsheet & Information Coefficient (IC) Engine.

Inspired by quantopian/alphalens and ml4t/skills.
Provides real-time mathematical validation of trading signals (OBI, CVD, micro-price, etc.)
without external cloud dependencies. Computes Spearman Rank IC, Information Ratio (IC IR),
Quantile Return Spread, Factor Autocorrelation, and Signal Decay Half-Life.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union


def _rank(values: List[float]) -> List[float]:
    """Compute fractional ranks for a sequence of values (ties get average rank)."""
    n = len(values)
    if n == 0:
        return []
    # Sort indices by value
    indexed = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    
    i = 0
    while i < n:
        j = i
        # Find all tied items
        while j < n - 1 and math.isclose(values[indexed[j]], values[indexed[j + 1]], rel_tol=1e-12, abs_tol=1e-12):
            j += 1
        avg_rank = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[indexed[k]] = avg_rank
        i = j + 1
    return ranks


def compute_spearman_rank_ic(factor_scores: List[float], forward_returns: List[float]) -> float:
    """Calculate the Spearman Rank Correlation Coefficient between factor scores and forward returns."""
    if len(factor_scores) != len(forward_returns):
        raise ValueError("factor_scores and forward_returns must have identical length")
    n = len(factor_scores)
    if n < 3:
        return 0.0

    rank_x = _rank(factor_scores)
    rank_y = _rank(forward_returns)

    mean_rx = sum(rank_x) / n
    mean_ry = sum(rank_y) / n

    cov = sum((rx - mean_rx) * (ry - mean_ry) for rx, ry in zip(rank_x, rank_y))
    var_x = sum((rx - mean_rx) ** 2 for rx in rank_x)
    var_y = sum((ry - mean_ry) ** 2 for ry in rank_y)

    denom = math.sqrt(var_x * var_y)
    if denom < 1e-12:
        return 0.0
    return max(-1.0, min(1.0, cov / denom))


@dataclass
class FactorObservation:
    """A single point-in-time factor observation and forward return pair."""
    timestamp_ns: int
    factor_score: float
    forward_returns: Dict[str, float] = field(default_factory=dict)  # e.g. {"1p": 0.0012, "5p": 0.0035}


@dataclass
class FactorTearsheetResult:
    """Summary metrics of a factor's predictive efficacy."""
    factor_name: str
    sample_size: int
    mean_ic: float
    std_ic: float
    ic_ir: float
    t_stat: float
    p_value: float
    positive_ic_pct: float
    quantile_spread_bps: float
    is_monotonic: bool
    quantile_returns_bps: Dict[str, float]
    factor_rank_autocorr: float
    decay_half_life_periods: float
    is_statistically_significant: bool


class FactorTearsheetEngine:
    """Real-time factor evaluation engine replicating Alphalens analytics for HFT micro-signals."""

    def __init__(self, factor_name: str = "TangoFactor", default_horizon: str = "1p") -> None:
        self.factor_name = factor_name
        self.default_horizon = default_horizon
        self.observations: List[FactorObservation] = []

    def record_observation(
        self,
        timestamp_ns: int,
        factor_score: float,
        forward_returns: Dict[str, float],
    ) -> None:
        """Add an observed factor score and its forward realized returns."""
        self.observations.append(
            FactorObservation(
                timestamp_ns=timestamp_ns,
                factor_score=float(factor_score),
                forward_returns={k: float(v) for k, v in forward_returns.items()},
            )
        )

    def clear(self) -> None:
        """Clear observations."""
        self.observations.clear()

    @property
    def count(self) -> int:
        return len(self.observations)

    def compute_rolling_ic(self, window: int = 30, horizon: Optional[str] = None) -> List[float]:
        """Compute rolling window Spearman Rank IC over time."""
        h = horizon or self.default_horizon
        valid_obs = [o for o in self.observations if h in o.forward_returns]
        if len(valid_obs) < window:
            return []

        rolling_ics: List[float] = []
        for i in range(window, len(valid_obs) + 1):
            subset = valid_obs[i - window : i]
            fx = [o.factor_score for o in subset]
            ret = [o.forward_returns[h] for o in subset]
            ic = compute_spearman_rank_ic(fx, ret)
            rolling_ics.append(ic)
        return rolling_ics

    def compute_quantile_spread(
        self, num_quantiles: int = 4, horizon: Optional[str] = None
    ) -> Tuple[Dict[str, float], float, bool]:
        """Group factor observations into quantiles and evaluate return spread and monotonicity.
        
        Returns:
            (quantile_returns_bps, top_bottom_spread_bps, is_monotonic)
        """
        h = horizon or self.default_horizon
        valid_obs = [o for o in self.observations if h in o.forward_returns]
        if len(valid_obs) < num_quantiles * 2:
            return {}, 0.0, False

        # Sort by factor score
        sorted_obs = sorted(valid_obs, key=lambda x: x.factor_score)
        n = len(sorted_obs)
        chunk_size = n / num_quantiles

        quantile_returns: Dict[str, float] = {}
        means: List[float] = []

        for q in range(num_quantiles):
            start_idx = int(q * chunk_size)
            end_idx = int((q + 1) * chunk_size) if q < num_quantiles - 1 else n
            bucket = sorted_obs[start_idx:end_idx]
            if not bucket:
                continue
            avg_return_bps = (sum(o.forward_returns[h] for o in bucket) / len(bucket)) * 10000.0
            q_name = f"Q{q + 1}"
            quantile_returns[q_name] = round(avg_return_bps, 2)
            means.append(avg_return_bps)

        if not means:
            return {}, 0.0, False

        spread_bps = round(means[-1] - means[0], 2)
        # Check monotonicity: each subsequent quantile should have higher or equal return
        is_monotonic = all(means[i] <= means[i + 1] for i in range(len(means) - 1))

        return quantile_returns, spread_bps, is_monotonic

    def compute_rank_autocorrelation(self, lag: int = 1) -> float:
        """Compute the factor rank autocorrelation between t and t-lag (factor stability/turnover)."""
        if len(self.observations) <= lag + 2:
            return 0.0
        scores_t = [self.observations[i].factor_score for i in range(lag, len(self.observations))]
        scores_t_minus = [self.observations[i - lag].factor_score for i in range(lag, len(self.observations))]
        return compute_spearman_rank_ic(scores_t, scores_t_minus)

    def estimate_decay_half_life(self, max_lags: int = 10) -> float:
        """Estimate the alpha half-life decay in periods using exponential decay fit on autocorrelations."""
        if len(self.observations) < max_lags + 5:
            return 1.0

        autocorrs: List[Tuple[int, float]] = []
        for lag in range(1, max_lags + 1):
            ac = self.compute_rank_autocorrelation(lag=lag)
            if ac > 0.01:
                autocorrs.append((lag, ac))

        if len(autocorrs) < 2:
            return 1.0

        # Fit y = exp(-lambda * t) => ln(y) = -lambda * t
        try:
            sum_t2 = sum(t * t for t, _ in autocorrs)
            sum_t_ln_ac = sum(t * math.log(max(1e-4, ac)) for t, ac in autocorrs)
            decay_lambda = -sum_t_ln_ac / (sum_t2 + 1e-12)
            if decay_lambda <= 1e-6:
                return float(max_lags * 2)
            half_life = math.log(2.0) / decay_lambda
            return round(max(0.1, min(100.0, half_life)), 2)
        except Exception:
            return 1.0

    def generate_tearsheet(
        self, horizon: Optional[str] = None, window: int = 20, num_quantiles: int = 4
    ) -> FactorTearsheetResult:
        """Generate a complete statistical tearsheet for the factor."""
        h = horizon or self.default_horizon
        valid_obs = [o for o in self.observations if h in o.forward_returns]
        n = len(valid_obs)

        if n < 5:
            return FactorTearsheetResult(
                factor_name=self.factor_name,
                sample_size=n,
                mean_ic=0.0,
                std_ic=0.0,
                ic_ir=0.0,
                t_stat=0.0,
                p_value=1.0,
                positive_ic_pct=0.0,
                quantile_spread_bps=0.0,
                is_monotonic=False,
                quantile_returns_bps={},
                factor_rank_autocorr=0.0,
                decay_half_life_periods=0.0,
                is_statistically_significant=False,
            )

        rolling_ics = self.compute_rolling_ic(window=min(window, n), horizon=h)
        if not rolling_ics:
            # Single batch IC
            all_fx = [o.factor_score for o in valid_obs]
            all_ret = [o.forward_returns[h] for o in valid_obs]
            single_ic = compute_spearman_rank_ic(all_fx, all_ret)
            rolling_ics = [single_ic]

        mean_ic = sum(rolling_ics) / len(rolling_ics)
        if len(rolling_ics) > 1:
            var_ic = sum((x - mean_ic) ** 2 for x in rolling_ics) / (len(rolling_ics) - 1)
            std_ic = math.sqrt(var_ic)
        else:
            std_ic = 1e-4

        ic_ir = mean_ic / (std_ic + 1e-9)

        # t-statistic for IC: t = IC * sqrt(N - 2) / sqrt(1 - IC^2)
        clamped_ic = max(-0.9999, min(0.9999, mean_ic))
        deg_freedom = max(1, n - 2)
        t_stat = clamped_ic * math.sqrt(deg_freedom) / math.sqrt(1.0 - clamped_ic ** 2)

        # Approximate p-value using normal distribution approximation
        z = abs(t_stat)
        p_value = 2.0 * (1.0 - 0.5 * (1.0 + math.erf(z / math.sqrt(2.0))))
        p_value = max(0.0001, min(1.0, p_value))

        pos_count = sum(1 for x in rolling_ics if x > 0)
        positive_ic_pct = round((pos_count / len(rolling_ics)) * 100.0, 1)

        q_returns, q_spread, is_monotonic = self.compute_quantile_spread(
            num_quantiles=num_quantiles, horizon=h
        )
        autocorr = self.compute_rank_autocorrelation(lag=1)
        half_life = self.estimate_decay_half_life(max_lags=10)

        # Significant if p_value < 0.05 and IC > 0.03
        is_significant = (p_value < 0.05) and (abs(mean_ic) >= 0.03)

        return FactorTearsheetResult(
            factor_name=self.factor_name,
            sample_size=n,
            mean_ic=round(mean_ic, 4),
            std_ic=round(std_ic, 4),
            ic_ir=round(ic_ir, 3),
            t_stat=round(t_stat, 3),
            p_value=round(p_value, 4),
            positive_ic_pct=positive_ic_pct,
            quantile_spread_bps=q_spread,
            is_monotonic=is_monotonic,
            quantile_returns_bps=q_returns,
            factor_rank_autocorr=round(autocorr, 3),
            decay_half_life_periods=half_life,
            is_statistically_significant=is_significant,
        )

    def render_ascii_tearsheet(self, result: FactorTearsheetResult) -> str:
        """Render a clean Alphalens-style ASCII tearsheet."""
        sig_badge = "[PASS: ALPHA EDGE DETECTED]" if result.is_statistically_significant else "[FAIL: INSUFFICIENT EDGE]"
        mono_badge = "YES (Consistent)" if result.is_monotonic else "NO (Non-monotonic)"
        
        q_lines = "  ".join([f"{k}: {v:+.1f} bps" for k, v in result.quantile_returns_bps.items()])
        
        report = f"""
================================================================================
                      TANGO QUANT ALPHA FACTOR TEARSHEET
================================================================================
Factor Name:           {result.factor_name:<20} Status: {sig_badge}
Observations Count:    {result.sample_size:<20} Default Horizon: {self.default_horizon}
--------------------------------------------------------------------------------
INFORMATION COEFFICIENT (IC) METRICS:
  Mean Spearman IC:    {result.mean_ic:>+8.4f}          Information Ratio (IC IR): {result.ic_ir:>+8.3f}
  IC Std Deviation:    {result.std_ic:>8.4f}          Positive IC Periods:       {result.positive_ic_pct:>7.1f}%
  t-Statistic:         {result.t_stat:>+8.3f}          p-Value:                   {result.p_value:>8.4f}
--------------------------------------------------------------------------------
QUANTILE PERFORMANCE & SPREAD:
  Quantiles (Q1->Q4):  {q_lines}
  Top-Bottom Spread:   {result.quantile_spread_bps:>+8.2f} bps
  Monotonic Ranking:   {mono_badge}
--------------------------------------------------------------------------------
FACTOR TURNOVER & DECAY DYNAMICS:
  Rank Autocorr (1p):  {result.factor_rank_autocorr:>8.3f}
  Alpha Half-Life:     {result.decay_half_life_periods:>8.2f} periods
================================================================================
"""
        return report.strip()
