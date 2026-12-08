"""
3-Tier Strategy Promotion Lifecycle Controller.
Enforces quantitative promotion gates across:
Tier 1: Backtest Gate (Sharpe >= 1.5, Max DD <= 12%, Walk-forward OOS gap <= 20%)
Tier 2: Paper/Demo Soak (Live WebSocket feeds, zero capital risk, minimum soak period)
Tier 3: Live Account Execution (Strict operator confirmation, separate API profile)
"""

from __future__ import annotations
import logging
from typing import Dict, List, Optional, Tuple, Any

from tango.core.enums import LifecycleState
from tango.storage.repository import Repository
from tango.pipeline.static_analyzer import analyze_strategy_source
from tango.pipeline.sandbox import run_sandbox_validation

logger = logging.getLogger("tango.pipeline.promotion")


class PromotionGateCriteria:
    def __init__(
        self,
        min_sharpe: float = 1.50,
        max_drawdown_pct: float = 12.0,
        min_win_rate: float = 52.0,
        min_profit_factor: float = 1.35,
        max_oos_gap_pct: float = 20.0,
        min_paper_trades: int = 25,
        min_paper_win_rate: float = 50.0,
    ):
        self.min_sharpe = min_sharpe
        self.max_drawdown_pct = max_drawdown_pct
        self.min_win_rate = min_win_rate
        self.min_profit_factor = min_profit_factor
        self.max_oos_gap_pct = max_oos_gap_pct
        self.min_paper_trades = min_paper_trades
        self.min_paper_win_rate = min_paper_win_rate


class StrategyPromotionController:
    def __init__(self, repo: Repository, criteria: Optional[PromotionGateCriteria] = None):
        self.repo = repo
        self.criteria = criteria or PromotionGateCriteria()

    def submit_and_validate(
        self,
        strategy_id: str,
        display_name: str,
        archetype: str,
        source_code: str,
        params: Dict[str, Any],
        version_label: str = "v1.0",
    ) -> Dict[str, Any]:
        """
        Runs Static AST analysis and Sandbox test synchronously.
        Saves version in 'warming_up' state if passed.
        """
        # Step 1: Static AST Analysis
        ast_passed, ast_errors = analyze_strategy_source(source_code)
        if not ast_passed:
            return {
                "success": False,
                "stage": "static_analysis",
                "errors": ast_errors,
            }

        # Step 2: Sandbox Execution
        sandbox_passed, sandbox_msg, instance = run_sandbox_validation(source_code)
        if not sandbox_passed:
            return {
                "success": False,
                "stage": "sandbox",
                "errors": [sandbox_msg],
            }

        # Step 3: Register in DB
        self.repo.save_strategy(strategy_id, display_name, archetype, source_type="user_submitted")
        version_id = self.repo.save_strategy_version(
            strategy_id=strategy_id,
            version_label=version_label,
            source_code=source_code,
            param_schema={},
            params=params,
            static_analysis_passed=True,
            sandbox_test_passed=True,
            backtest_gate_passed=False,
            lifecycle_state=LifecycleState.WARMING_UP.value,
        )

        return {
            "success": True,
            "version_id": version_id,
            "strategy_id": strategy_id,
            "stage": "ready_for_backtest",
            "message": "Static AST & Sandbox passed. Ready for Backtest Gate evaluation.",
        }

    def evaluate_backtest_gate(self, metrics: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Evaluates quantitative backtest performance against Tier-1 promotion gate.
        """
        reasons: List[str] = []
        sharpe = float(metrics.get("sharpe_ratio", 0))
        max_dd = float(metrics.get("max_drawdown_pct", 100))
        win_rate = float(metrics.get("win_rate", 0))
        pf = float(metrics.get("profit_factor", 0))
        oos_gap = float(metrics.get("oos_gap", 100))

        if sharpe < self.criteria.min_sharpe:
            reasons.append(f"Sharpe Ratio {sharpe:.2f} is below minimum {self.criteria.min_sharpe:.2f}.")
        if max_dd > self.criteria.max_drawdown_pct:
            reasons.append(f"Max Drawdown {max_dd:.2f}% exceeds ceiling {self.criteria.max_drawdown_pct:.2f}%.")
        if win_rate < self.criteria.min_win_rate:
            reasons.append(f"Win Rate {win_rate:.1f}% is below minimum {self.criteria.min_win_rate:.1f}%.")
        if pf < self.criteria.min_profit_factor:
            reasons.append(f"Profit Factor {pf:.2f} is below minimum {self.criteria.min_profit_factor:.2f}.")
        if oos_gap > self.criteria.max_oos_gap_pct:
            reasons.append(f"Walk-Forward OOS Gap {oos_gap:.1f}% indicates overfitting (max {self.criteria.max_oos_gap_pct:.1f}%).")

        passed = len(reasons) == 0
        return passed, reasons

    def promote_to_shadow_demo(self, strategy_id: str, version_id: str, backtest_metrics: Dict[str, Any]) -> Tuple[bool, str]:
        """Promotes strategy from WARMING_UP to SHADOW (Demo/Paper mode)."""
        passed, reasons = self.evaluate_backtest_gate(backtest_metrics)
        if not passed:
            return False, f"Backtest Gate Failed: {'; '.join(reasons)}"

        self.repo.update_strategy_lifecycle(strategy_id, LifecycleState.SHADOW.value)
        self.repo.log_audit("INFO", "PROMOTION", f"Strategy '{strategy_id}' promoted to SHADOW (Demo mode).")
        return True, f"Strategy '{strategy_id}' passed Backtest Gate. Successfully promoted to DEMO / SHADOW mode."

    def promote_to_live(self, strategy_id: str, operator_confirmed: bool) -> Tuple[bool, str]:
        """
        Promotes strategy from SHADOW to LIVE.
        Requires explicit operator confirmation and checks Demo soak metrics.
        """
        if not operator_confirmed:
            return False, "Live promotion aborted: Operator manual confirmation required."

        # Verify strategy confidence & trade count from paper soak
        strats = self.repo.get_strategies_with_details()
        target = next((s for s in strats if s["strategy_id"] == strategy_id), None)
        if not target:
            return False, f"Strategy '{strategy_id}' not found."

        trade_count = target.get("trade_count", 0)
        win_count = target.get("win_count", 0)
        paper_win_rate = (win_count / max(1, trade_count)) * 100.0

        if trade_count < self.criteria.min_paper_trades:
            return False, f"Paper Soak Gate Failed: Requires at least {self.criteria.min_paper_trades} paper trades (currently {trade_count})."

        if paper_win_rate < self.criteria.min_paper_win_rate:
            return False, f"Paper Soak Gate Failed: Win rate {paper_win_rate:.1f}% is below {self.criteria.min_paper_win_rate:.1f}%."

        self.repo.update_strategy_lifecycle(strategy_id, LifecycleState.LIVE.value)
        self.repo.log_audit("WARNING", "PROMOTION", f"LIVE CAPITAL DEPLOYED: Strategy '{strategy_id}' promoted to LIVE.")
        return True, f"Strategy '{strategy_id}' successfully promoted to LIVE CAPITAL execution."
