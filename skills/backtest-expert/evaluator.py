"""
Backtest Expert Evaluation Engine & Quality Assessor.
Implements the Backtesting Methodology Reference scoring guidelines:
- Profit Factor discrete linear scoring (0-8 pts)
- Parameter count over-optimization penalty (<=4 ideal, 5-6 acceptable, >=7 over-fit flag)
- Sample size thresholds (30 min, 100 pref, 200+ high conf)
- Time period robustness (5 yr min, 10+ yr pref)
- Friction and slippage audit verification
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional


@dataclass
class BacktestMetrics:
    total_trades: int
    win_rate_pct: float
    avg_win_pct: float
    avg_loss_pct: float
    max_drawdown_pct: float
    years_tested: float
    num_parameters: int
    profit_factor: Optional[float] = None
    slippage_tested: bool = False
    universe: str = ""
    strategy_name: str = ""
    data_period: str = ""


@dataclass
class EvaluationReport:
    total_score: float
    verdict: str  # "DEPLOY", "REFINE", "ABANDON", "HOLD"
    profit_factor: float
    profit_factor_score: int
    parameter_risk_flag: bool
    sample_confidence: str
    time_robustness: str
    slippage_modeled: bool
    findings: List[str] = field(default_factory=list)
    action_plan: str = ""


def compute_profit_factor(win_rate_pct: float, avg_win_pct: float, avg_loss_pct: float) -> float:
    """Computes gross profit factor from win rate and average win/loss percentages."""
    p_win = win_rate_pct / 100.0
    p_loss = (100.0 - win_rate_pct) / 100.0
    avg_loss_abs = abs(avg_loss_pct)
    if p_loss * avg_loss_abs <= 0:
        return 99.0
    return (p_win * avg_win_pct) / (p_loss * avg_loss_abs)


def score_profit_factor(pf: float) -> int:
    """
    Scores profit factor (PF) as one component of Risk Management (0-8 points).
    Linear continuous interpolation with discrete integer truncation:
      PF < 1.0 -> 0 points (unprofitable)
      PF 1.0 to 3.0 -> int((PF - 1.0) / 2.0 * 8)
      PF >= 3.0 -> 8 points (capped)
    """
    if pf < 1.0:
        return 0
    elif pf >= 3.0:
        return 8
    else:
        return int((pf - 1.0) / 2.0 * 8)


def evaluate_backtest(metrics: BacktestMetrics) -> EvaluationReport:
    """
    Evaluates backtest metrics according to the Backtesting Methodology Reference.
    Returns EvaluationReport with score and verdict.
    """
    findings: List[str] = []

    # 1. HOLD Gate Checks
    if not metrics.slippage_tested:
        findings.append("CRITICAL: Slippage was not tested or modeled. Mandates HOLD protocol.")
        return EvaluationReport(
            total_score=0.0,
            verdict="HOLD",
            profit_factor=0.0,
            profit_factor_score=0,
            parameter_risk_flag=metrics.num_parameters >= 7,
            sample_confidence="UNVERIFIED",
            time_robustness="UNVERIFIED",
            slippage_modeled=False,
            findings=findings,
            action_plan="Re-run backtest with realistic slippage (1.5-2x baseline friction) before scoring.",
        )

    # 2. Profit Factor
    pf = metrics.profit_factor
    if pf is None:
        pf = compute_profit_factor(metrics.win_rate_pct, metrics.avg_win_pct, metrics.avg_loss_pct)
    pf_score = score_profit_factor(pf)
    findings.append(f"Profit Factor: {pf:.2f} (Scored {pf_score}/8 pts in Risk Management).")

    # 3. Sample Size Evaluation
    if metrics.total_trades < 30:
        sample_conf = "FAIL (<30 trades)"
        findings.append(f"Trade sample count ({metrics.total_trades}) below absolute minimum of 30.")
    elif metrics.total_trades < 100:
        sample_conf = "MINIMAL (30-99 trades)"
        findings.append(f"Trade count ({metrics.total_trades}) meets minimum 30 but below preferred 100.")
    elif metrics.total_trades < 200:
        sample_conf = "PREFERRED (100-199 trades)"
        findings.append(f"Trade count ({metrics.total_trades}) satisfies preferred sample threshold.")
    else:
        sample_conf = "HIGH CONFIDENCE (200+ trades)"
        findings.append(f"Robust sample size ({metrics.total_trades}) provides high statistical confidence.")

    # 4. Time Period Robustness
    if metrics.years_tested < 5.0:
        time_rob = "FAIL (<5 years)"
        findings.append(f"Testing period ({metrics.years_tested:.1f}y) does not meet 5-year minimum.")
    elif metrics.years_tested < 10.0:
        time_rob = "ACCEPTABLE (5-9.9 years)"
        findings.append(f"Testing period ({metrics.years_tested:.1f}y) meets minimum 5-year requirement.")
    else:
        time_rob = "PREFERRED (10+ years)"
        findings.append(f"Extensive testing period ({metrics.years_tested:.1f}y) spans multiple full cycles.")

    # 5. Over-fitting & Parameter Count
    param_flag = metrics.num_parameters >= 7
    if param_flag:
        findings.append(f"OVER-OPTIMIZATION WARNING: {metrics.num_parameters} parameters (threshold >= 7). High curve-fitting risk.")
    elif metrics.num_parameters <= 4:
        findings.append(f"Parameter count ({metrics.num_parameters}) is ideal (<= 4). Low curve-fitting risk.")
    else:
        findings.append(f"Parameter count ({metrics.num_parameters}) is acceptable (5-6).")

    # 6. Aggregate Score Calculation (out of 100)
    # Risk Management (20 pts) -> PF contributes up to 8 pts, Max Drawdown contributes up to 12 pts
    dd_score = max(0, 12 - int(metrics.max_drawdown_pct / 2.5))
    risk_mgmt_score = pf_score + dd_score

    # Sample Quality & Expectancy (30 pts)
    sample_score = 10 if metrics.total_trades >= 200 else (6 if metrics.total_trades >= 100 else (2 if metrics.total_trades >= 30 else 0))
    time_score = 10 if metrics.years_tested >= 10.0 else (6 if metrics.years_tested >= 5.0 else 0)
    expectancy_score = 10 if pf >= 2.0 else (6 if pf >= 1.5 else (2 if pf >= 1.2 else 0))
    data_quality_score = sample_score + time_score + expectancy_score

    # Parameter & Simplicity (25 pts)
    param_score = 25 if metrics.num_parameters <= 3 else (20 if metrics.num_parameters <= 4 else (12 if metrics.num_parameters <= 6 else 0))

    # Friction Robustness (25 pts)
    friction_score = 25 if metrics.slippage_tested else 0

    total_score = float(risk_mgmt_score + data_quality_score + param_score + friction_score)

    # 7. Final Verdict
    if metrics.total_trades < 30 or metrics.years_tested < 5.0 or pf < 1.15:
        verdict = "ABANDON"
        action = "Strategy fails minimum viability criteria. Abandon or fundamentally redesign hypothesis."
    elif total_score >= 80 and not param_flag and metrics.total_trades >= 100:
        verdict = "DEPLOY"
        action = "High statistical edge and robust parameters. Proceed to paper incubation and risk governance."
    elif total_score >= 50:
        verdict = "REFINE"
        action = "Viable core edge but requires parameter reduction, stress testing, or broader sample size."
    else:
        verdict = "ABANDON"
        action = "Low score under friction. Edge does not survive pessimistic assumptions."

    return EvaluationReport(
        total_score=total_score,
        verdict=verdict,
        profit_factor=round(pf, 3),
        profit_factor_score=pf_score,
        parameter_risk_flag=param_flag,
        sample_confidence=sample_conf,
        time_robustness=time_rob,
        slippage_modeled=metrics.slippage_tested,
        findings=findings,
        action_plan=action,
    )
