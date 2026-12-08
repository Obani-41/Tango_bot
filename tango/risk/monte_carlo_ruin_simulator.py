"""Tango Risk: Monte Carlo Trade Path & Ruin Probability Simulator.

Inspired by reddygopalkrishna/trading-skills (tradekit/montecarlo.py) and
tradermonty/claude-trading-skills.

Performs high-speed bootstrapping of realized trade returns across 10,000 synthetic paths
to evaluate:
1. Risk of Ruin (Probability of hitting liquidation floor, e.g. $15.00 on $30 balance).
2. Quantile distribution of Maximum Drawdowns (50th, 95th, 99th percentile).
3. Probability and trade-horizon to hit compounding milestones ($50, $100, $1,000).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class SimulationConfig:
    """Configuration for Monte Carlo path simulation."""
    initial_balance: float = 30.0
    ruin_threshold: float = 15.0  # 50% drawdown liquidation buffer
    num_simulations: int = 10_000
    horizon_trades: int = 100
    target_milestones: Tuple[float, ...] = (50.0, 100.0, 500.0, 1000.0)


@dataclass
class MonteCarloReport:
    """Summary metrics of Monte Carlo path simulations."""
    initial_balance: float
    ruin_threshold: float
    num_simulations: int
    horizon_trades: int
    probability_of_ruin: float  # Percentage [0.0, 100.0]
    median_final_equity: float
    p05_final_equity: float
    p95_final_equity: float
    median_max_drawdown_pct: float
    p95_max_drawdown_pct: float
    p99_max_drawdown_pct: float
    milestone_probabilities: Dict[str, float]
    is_safe_for_live_trading: bool


class MonteCarloRuinSimulator:
    """Bootstraps trade returns to model tail risk and account survivability."""

    def __init__(self, config: Optional[SimulationConfig] = None) -> None:
        self.config = config or SimulationConfig()

    def simulate(
        self,
        trade_returns_usd: List[float],
        seed: Optional[int] = 42,
    ) -> MonteCarloReport:
        """Execute Monte Carlo simulation using bootstrapped trade PnLs."""
        if not trade_returns_usd:
            raise ValueError("trade_returns_usd cannot be empty")

        if seed is not None:
            random.seed(seed)

        cfg = self.config
        ruin_count = 0
        final_equities: List[float] = []
        max_drawdowns_pct: List[float] = []
        milestone_hits: Dict[float, int] = {m: 0 for m in cfg.target_milestones}

        n_trades = len(trade_returns_usd)

        for _ in range(cfg.num_simulations):
            equity = cfg.initial_balance
            peak_equity = equity
            sim_max_dd_pct = 0.0
            hit_ruin = False
            hit_milestones_this_sim = set()

            for _ in range(cfg.horizon_trades):
                # Sample random trade PnL with replacement
                pnl = trade_returns_usd[random.randint(0, n_trades - 1)]
                equity += pnl

                # Track peak and drawdown
                if equity > peak_equity:
                    peak_equity = equity
                dd = peak_equity - equity
                dd_pct = (dd / peak_equity) * 100.0 if peak_equity > 0 else 0.0
                if dd_pct > sim_max_dd_pct:
                    sim_max_dd_pct = dd_pct

                # Check milestones
                for m in cfg.target_milestones:
                    if equity >= m and m not in hit_milestones_this_sim:
                        milestone_hits[m] += 1
                        hit_milestones_this_sim.add(m)

                # Check ruin
                if equity <= cfg.ruin_threshold:
                    hit_ruin = True
                    break

            if hit_ruin:
                ruin_count += 1

            final_equities.append(equity)
            max_drawdowns_pct.append(sim_max_dd_pct)

        final_equities.sort()
        max_drawdowns_pct.sort()

        prob_ruin = (ruin_count / cfg.num_simulations) * 100.0
        n_sims = cfg.num_simulations

        p05_eq = final_equities[int(0.05 * n_sims)]
        med_eq = final_equities[int(0.50 * n_sims)]
        p95_eq = final_equities[int(0.95 * n_sims)]

        med_dd = max_drawdowns_pct[int(0.50 * n_sims)]
        p95_dd = max_drawdowns_pct[int(0.95 * n_sims)]
        p99_dd = max_drawdowns_pct[int(0.99 * n_sims)]

        milestone_probs = {
            f"${m:.0f}": round((count / n_sims) * 100.0, 2)
            for m, count in milestone_hits.items()
        }

        # Safe if ruin probability is under 1.0% and 95th percentile DD is under 30%
        is_safe = (prob_ruin < 1.0) and (p95_dd < 30.0)

        return MonteCarloReport(
            initial_balance=cfg.initial_balance,
            ruin_threshold=cfg.ruin_threshold,
            num_simulations=cfg.num_simulations,
            horizon_trades=cfg.horizon_trades,
            probability_of_ruin=round(prob_ruin, 2),
            median_final_equity=round(med_eq, 2),
            p05_final_equity=round(p05_eq, 2),
            p95_final_equity=round(p95_eq, 2),
            median_max_drawdown_pct=round(med_dd, 2),
            p95_max_drawdown_pct=round(p95_dd, 2),
            p99_max_drawdown_pct=round(p99_dd, 2),
            milestone_probabilities=milestone_probs,
            is_safe_for_live_trading=is_safe,
        )

    def render_ascii_report(self, report: MonteCarloReport) -> str:
        """Render a clean terminal report of Monte Carlo simulation results."""
        safety_badge = "[PASSED: HIGH SURVIVABILITY]" if report.is_safe_for_live_trading else "[FAILED: EXCESSIVE RISK OF RUIN]"
        
        milestone_str = " | ".join([f"{k}: {v:.1f}%" for k, v in report.milestone_probabilities.items()])

        return f"""
================================================================================
               TANGO MONTE CARLO RUIN & COMPOUNDING SIMULATOR
================================================================================
Starting Capital:      ${report.initial_balance:.2f}         Safety Status: {safety_badge}
Ruin Floor Threshold:  ${report.ruin_threshold:.2f}         Simulated Paths: {report.num_simulations:,}
Trade Horizon:         {report.horizon_trades} trades
--------------------------------------------------------------------------------
SURVIVABILITY & RUIN METRICS:
  Probability of Ruin: {report.probability_of_ruin:>6.2f}%         (Account <= ${report.ruin_threshold:.2f})
  5th %ile Equity:     ${report.p05_final_equity:>6.2f}         (Conservative lower bound)
  Median Final Equity: ${report.median_final_equity:>6.2f}         (Expected base case)
  95th %ile Equity:    ${report.p95_final_equity:>6.2f}         (Bullish upside)
--------------------------------------------------------------------------------
DRAWDOWN PERCENTILES:
  Median Max Drawdown: {report.median_max_drawdown_pct:>6.2f}%
  95th %ile Drawdown:  {report.p95_max_drawdown_pct:>6.2f}%
  99th %ile Drawdown:  {report.p99_max_drawdown_pct:>6.2f}%
--------------------------------------------------------------------------------
COMPOUNDING MILESTONE PROBABILITIES:
  {milestone_str}
================================================================================
""".strip()
