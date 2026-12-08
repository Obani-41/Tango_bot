#!/usr/bin/env python3
"""
Backtest Evaluation Script (backtest-expert)
Automated quantitative scoring across 5 dimensions:
- Sample Size (0-20)
- Expectancy (0-20)
- Risk Management (0-20, with integer-truncated PF 0-8 pts)
- Robustness (0-20)
- Execution Realism (0-20)

Enforces authoritative decision gate hierarchy:
1. NOT_EVALUABLE (fewer than 30 trades or profit-factor overflow)
2. REJECT (negative or zero expectancy)
3. RISK_LIMIT_EXCEEDED (drawdown >= 50% or > max-acceptable-drawdown-pct)
4. VALIDATION_REQUIRED (missing slippage test, <5 years tested, or too_good)
5. Score-based: DEPLOY / REFINE / ABANDON
"""

from __future__ import annotations
import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def score_profit_factor(pf: Optional[float], pf_status: str) -> int:
    """
    Continuous linear interpolation with discrete integer truncation:
    PF < 1.0 -> 0 pts
    PF 1.0 to 3.0 -> int((PF - 1.0) / 2.0 * 8)
    PF >= 3.0 -> 8 pts
    """
    if pf_status == "NO_LOSSES":
        return 8
    if pf is None or pf < 1.0:
        return 0
    if pf >= 3.0:
        return 8
    return int((pf - 1.0) / 2.0 * 8)


def calculate_metrics(
    total_trades: int,
    win_rate: float,
    avg_win_pct: float,
    avg_loss_pct: float,
    max_drawdown_pct: float,
    years_tested: float,
    num_parameters: int,
    slippage_tested: bool,
    max_acceptable_dd_pct: float,
) -> Dict[str, Any]:
    p_win = win_rate / 100.0
    p_loss = (100.0 - win_rate) / 100.0
    loss_mag = abs(avg_loss_pct)

    gross_profit = p_win * avg_win_pct
    gross_loss = p_loss * loss_mag
    expectancy = gross_profit - gross_loss

    # Profit factor calculation & status
    if gross_loss == 0.0 and gross_profit > 0.0:
        profit_factor = None
        profit_factor_status = "NO_LOSSES"
    elif gross_loss == 0.0 and gross_profit == 0.0:
        profit_factor = None
        profit_factor_status = "UNDEFINED_ZERO_GROSS"
    else:
        ratio = gross_profit / gross_loss
        if math.isinf(ratio) or math.isnan(ratio) or ratio > 1000.0:
            profit_factor = None
            profit_factor_status = "OVERFLOW"
        else:
            profit_factor = round(ratio, 3)
            profit_factor_status = "FINITE"

    # --- Dimension Scoring ---
    # 1. Sample Size (0-20)
    if total_trades < 30:
        sample_score = 0
    elif total_trades < 100:
        sample_score = 8
    elif total_trades < 200:
        sample_score = 15
    else:
        sample_score = 20

    # 2. Expectancy (0-20)
    if expectancy <= 0:
        expectancy_score = 0
    else:
        # Scale expectancy positively up to 20 pts
        # e.g., expectancy 0.2% -> 8 pts, 0.5% -> 14 pts, 1.0%+ -> 20 pts
        expectancy_score = min(20, max(2, int(expectancy * 20.0)))

    # 3. Risk Management (0-20)
    # PF contributes 0-8 pts, drawdown contributes 0-12 pts
    pf_score = score_profit_factor(profit_factor, profit_factor_status)
    if max_drawdown_pct >= 50.0:
        dd_score = 0
    else:
        dd_score = max(0, 12 - int(max_drawdown_pct / 3.5))
    risk_mgmt_score = pf_score + dd_score

    # 4. Robustness (0-20)
    # Parameter simplicity (0-10 pts)
    if num_parameters >= 7:
        param_score = 0
    elif num_parameters >= 5:
        param_score = 5
    elif num_parameters == 4:
        param_score = 8
    else:
        param_score = 10

    # Time period (0-10 pts)
    if years_tested < 5.0:
        time_score = 0
    elif years_tested < 8.0:
        time_score = 5
    elif years_tested < 10.0:
        time_score = 8
    else:
        time_score = 10
    robustness_score = param_score + time_score

    # 5. Execution Realism (0-20)
    execution_score = 20 if slippage_tested else 0

    quality_score = min(100, sample_score + expectancy_score + risk_mgmt_score + robustness_score + execution_score)

    # --- Blocking Reasons & Gates ---
    blocking_reasons: List[str] = []

    if profit_factor_status == "OVERFLOW":
        blocking_reasons.append("profit_factor_overflow")
    if total_trades < 30:
        blocking_reasons.append("small_sample")
    if expectancy < 0:
        blocking_reasons.append("negative_expectancy")
    elif expectancy == 0:
        blocking_reasons.append("zero_expectancy")
    if max_drawdown_pct >= 50.0:
        blocking_reasons.append("excessive_drawdown")
    if max_drawdown_pct > max_acceptable_dd_pct:
        blocking_reasons.append("risk_limit_exceeded")
    if not slippage_tested:
        blocking_reasons.append("no_slippage_test")
    if years_tested < 5.0:
        blocking_reasons.append("short_test_period")
    if win_rate > 90.0 and max_drawdown_pct < 5.0:
        blocking_reasons.append("too_good")

    # --- Authoritative Decision Hierarchy ---
    # 1. NOT_EVALUABLE
    if total_trades < 30 or profit_factor_status == "OVERFLOW":
        decision = "NOT_EVALUABLE"
    # 2. REJECT
    elif expectancy <= 0:
        decision = "REJECT"
    # 3. RISK_LIMIT_EXCEEDED
    elif max_drawdown_pct >= 50.0 or max_drawdown_pct > max_acceptable_dd_pct:
        decision = "RISK_LIMIT_EXCEEDED"
    # 4. VALIDATION_REQUIRED
    elif not slippage_tested or years_tested < 5.0 or (win_rate > 90.0 and max_drawdown_pct < 5.0):
        decision = "VALIDATION_REQUIRED"
    # 5. Score-based
    elif quality_score >= 80 and num_parameters < 7 and total_trades >= 100:
        decision = "DEPLOY"
    elif quality_score >= 50:
        decision = "REFINE"
    else:
        decision = "ABANDON"

    # --- Conservative Verdict Compatibility Mapping ---
    if decision == "DEPLOY":
        verdict = "Deploy"
    elif decision in ("REFINE", "VALIDATION_REQUIRED"):
        verdict = "Refine"
    else:
        verdict = "Abandon"

    return {
        "decision": decision,
        "verdict": verdict,
        "quality_score": quality_score,
        "blocking_reasons": blocking_reasons,
        "expectancy_pct": round(expectancy, 4),
        "profit_factor": profit_factor,
        "profit_factor_status": profit_factor_status,
        "profit_factor_score": pf_score,
        "dimensions": {
            "sample_size": sample_score,
            "expectancy": expectancy_score,
            "risk_management": risk_mgmt_score,
            "robustness": robustness_score,
            "execution_realism": execution_score,
        },
        "inputs": {
            "total_trades": total_trades,
            "win_rate": win_rate,
            "avg_win_pct": avg_win_pct,
            "avg_loss_pct": avg_loss_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "years_tested": years_tested,
            "num_parameters": num_parameters,
            "slippage_tested": slippage_tested,
            "max_acceptable_drawdown_pct": max_acceptable_dd_pct,
        },
    }


def generate_markdown_report(data: Dict[str, Any], timestamp_str: str) -> str:
    inp = data["inputs"]
    dims = data["dimensions"]
    reasons = data["blocking_reasons"]
    pf_str = f"{data['profit_factor']:.2f}" if data["profit_factor"] is not None else data["profit_factor_status"]

    md = f"""# Backtest Evaluation Report
**Timestamp:** {timestamp_str}  
**Authoritative Decision:** `{data['decision']}`  
**Compatibility Verdict:** **{data['verdict']}**  
**Quality Score:** **{data['quality_score']} / 100**

---

## 1. Key Metrics & Expectancy
| Metric | Value |
| :--- | :--- |
| **Total Trades** | {inp['total_trades']} |
| **Win Rate** | {inp['win_rate']}% |
| **Average Win** | {inp['avg_win_pct']}% |
| **Average Loss** | {inp['avg_loss_pct']}% |
| **Expectancy per Trade** | {data['expectancy_pct']}% |
| **Profit Factor** | {pf_str} (Status: `{data['profit_factor_status']}`) |
| **Max Drawdown** | {inp['max_drawdown_pct']}% (Limit: {inp['max_acceptable_drawdown_pct']}%) |
| **Years Tested** | {inp['years_tested']} years |
| **Parameters** | {inp['num_parameters']} |
| **Slippage Tested** | {'YES' if inp['slippage_tested'] else 'NO'} |

---

## 2. Dimensional Score Breakdown (0–100)
| Dimension | Score | Max | Notes |
| :--- | :---: | :---: | :--- |
| **Sample Size** | {dims['sample_size']} | 20 | Trade count significance threshold |
| **Expectancy** | {dims['expectancy']} | 20 | Edge magnitude per trade |
| **Risk Management** | {dims['risk_management']} | 20 | PF component ({data['profit_factor_score']}/8) + Drawdown |
| **Robustness** | {dims['robustness']} | 20 | Parameter simplicity + Testing timeframe |
| **Execution Realism** | {dims['execution_realism']} | 20 | Friction & slippage modeled |
| **Total Quality Score** | **{data['quality_score']}** | **100** | Diagnostic composite |

---

## 3. Decision Gates & Blocking Reasons
- **Active Blocking Reasons:** {', '.join(f'`{r}`' for r in reasons) if reasons else 'None'}
"""
    if data["decision"] == "NOT_EVALUABLE":
        md += "\n> ⚠️ **NOT EVALUABLE**: Sample size < 30 trades or profit factor overflow. Cannot reliably evaluate statistical validity.\n"
    elif data["decision"] == "REJECT":
        md += "\n> ❌ **REJECTED**: Strategy exhibits zero or negative mathematical expectancy.\n"
    elif data["decision"] == "RISK_LIMIT_EXCEEDED":
        md += "\n> 🛑 **RISK LIMIT EXCEEDED**: Max drawdown exceeds acceptable threshold.\n"
    elif data["decision"] == "VALIDATION_REQUIRED":
        md += "\n> 🔍 **VALIDATION REQUIRED**: Missing realistic slippage test, testing period < 5 years, or results appear suspiciously overfit (`too_good`).\n"
    elif data["decision"] == "DEPLOY":
        md += "\n> ✅ **DEPLOY**: Strategy satisfies statistical confidence, survives friction stress, and qualifies for incubation.\n"
    elif data["decision"] == "REFINE":
        md += "\n> 🔄 **REFINE**: Strategy shows viable core edge but requires parameter reduction or broader sample testing.\n"
    elif data["decision"] == "ABANDON":
        md += "\n> ⏹️ **ABANDON**: Strategy fails robustness under stress.\n"

    return md


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate quantitative backtest results.")
    parser.add_argument("--total-trades", type=int, required=True, help="Total closed trades in backtest")
    parser.add_argument("--win-rate", type=float, required=True, help="Win rate percentage (0-100)")
    parser.add_argument("--avg-win-pct", type=float, required=True, help="Average winning trade percentage")
    parser.add_argument("--avg-loss-pct", type=float, required=True, help="Average losing trade percentage")
    parser.add_argument("--max-drawdown-pct", type=float, required=True, help="Maximum drawdown percentage (0-100)")
    parser.add_argument("--years-tested", type=float, required=True, help="Total testing duration in years")
    parser.add_argument("--num-parameters", type=int, required=True, help="Number of optimized/free parameters")
    parser.add_argument("--slippage-tested", action="store_true", help="Set flag if slippage & commissions were modeled")
    parser.add_argument("--max-acceptable-drawdown-pct", type=float, default=50.0, help="Custom max acceptable drawdown ceiling (default 50.0)")
    parser.add_argument("--output-dir", type=str, default="reports", help="Directory to save output reports")

    args = parser.parse_args()

    # Input validation
    if (
        args.total_trades < 0
        or args.win_rate < 0.0
        or args.win_rate > 100.0
        or args.avg_win_pct < 0.0
        or args.max_drawdown_pct < 0.0
        or args.max_drawdown_pct > 100.0
        or args.years_tested <= 0.0
        or args.num_parameters < 0
        or args.max_acceptable_drawdown_pct <= 0.0
    ):
        sys.stderr.write("Error: Invalid inputs provided. Exiting with code 1.\n")
        sys.exit(1)

    eval_data = calculate_metrics(
        total_trades=args.total_trades,
        win_rate=args.win_rate,
        avg_win_pct=args.avg_win_pct,
        avg_loss_pct=args.avg_loss_pct,
        max_drawdown_pct=args.max_drawdown_pct,
        years_tested=args.years_tested,
        num_parameters=args.num_parameters,
        slippage_tested=args.slippage_tested,
        max_acceptable_dd_pct=args.max_acceptable_drawdown_pct,
    )

    now = datetime.now(timezone.utc)
    ts_str = now.strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / f"backtest_eval_{ts_str}.json"
    md_path = out_dir / f"backtest_eval_{ts_str}.md"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(eval_data, f, indent=2)

    md_content = generate_markdown_report(eval_data, now.isoformat())
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    pf_display = f"{eval_data['profit_factor']:.2f}" if eval_data["profit_factor"] is not None else eval_data["profit_factor_status"]
    print("=" * 60)
    print(" BACKTEST EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Decision:         {eval_data['decision']}")
    print(f"Verdict:          {eval_data['verdict']}")
    print(f"Quality Score:    {eval_data['quality_score']}/100")
    print(f"Expectancy:       {eval_data['expectancy_pct']}% per trade")
    print(f"Profit Factor:    {pf_display}")
    print(f"Blocking Reasons: {eval_data['blocking_reasons']}")
    print("-" * 60)
    print(f"JSON Report:      {json_path}")
    print(f"Markdown Report:  {md_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()
