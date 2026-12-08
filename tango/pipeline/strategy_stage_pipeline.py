"""Tango Pipeline: 4-Stage Strategy Promotion Lifecycle Pipeline.

Enforces the rigorous 4-stage progression:
1. BACKTEST: Historical market data starting from 2024-01-01 (DSR >= 0.80, Sharpe >= 1.5, Max DD <= 12%, E > 0).
2. DEMO: Paper trading soak with realistic slippage & fee simulation (min 25 trades, win rate >= 50%).
3. LIVE-PARITY DEMO: Real-time shadow execution on live exchange WebSocket feeds (latency <= 25us, min notional >= $5.00, sentiment alignment).
4. LIVE ACCOUNT: Real capital deployment with micro-capital protection ($30 base) and operator confirmation.

A strategy CANNOT skip any stage or deploy live capital without passing all preceding stages.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from tango.core.fast_core import compute_sentiment_score_fast, portfolio_security_gate_fast
from tango.analytics.expectancy_optimizer import ExpectancyOptimizer, TradeRecord
from tango.backtest.deflated_sharpe_validator import DeflatedSharpeValidator

logger = logging.getLogger("tango.pipeline.stage_pipeline")


class StrategyStage(str, Enum):
    BACKTEST = "backtest"                     # Stage 1
    DEMO = "demo"                             # Stage 2
    LIVE_PARITY_DEMO = "live_parity_demo"     # Stage 3
    LIVE_ACCOUNT = "live_account"             # Stage 4


class StageTransitionError(Exception):
    """Raised when an illegal stage transition is attempted."""
    pass


@dataclass
class StageGateCriteria:
    """Quantitative thresholds required for each stage promotion."""
    # Stage 1: Backtest Gate
    backtest_earliest_date: str = "2024-01-01"
    backtest_min_trades: int = 25
    backtest_min_sharpe: float = 1.50
    backtest_max_dd_pct: float = 12.0
    backtest_min_win_rate_pct: float = 52.0
    backtest_min_profit_factor: float = 1.35
    backtest_min_dsr: float = 0.80

    # Stage 2: Demo (Paper) Gate
    demo_min_trades: int = 25
    demo_min_win_rate_pct: float = 50.0
    demo_min_profit_factor: float = 1.10

    # Stage 3: Live-Parity Shadow Gate
    live_parity_min_ticks: int = 50
    live_parity_max_latency_us: float = 25.0
    live_parity_min_sentiment: float = -0.10
    live_parity_min_notional_usd: float = 5.0

    # Stage 4: Live Account Gate
    require_operator_confirmation: bool = True
    account_equity_floor_usd: float = 30.0


@dataclass
class StrategyStageState:
    """State record for a single strategy's journey through the 4-stage pipeline."""
    strategy_id: str
    current_stage: StrategyStage = StrategyStage.BACKTEST
    backtest_passed: bool = False
    backtest_metrics: Dict[str, Any] = field(default_factory=dict)
    
    demo_trades_count: int = 0
    demo_wins: int = 0
    demo_pnl: float = 0.0
    demo_passed: bool = False
    
    live_parity_ticks_count: int = 0
    live_parity_latencies: List[float] = field(default_factory=list)
    live_parity_sentiments: List[float] = field(default_factory=list)
    live_parity_passed: bool = False
    
    live_account_approved: bool = False
    history: List[str] = field(default_factory=list)


class StrategyStagePipeline:
    """Orchestrates and enforces the 4-stage strategy progression."""

    def __init__(self, criteria: Optional[StageGateCriteria] = None) -> None:
        self.criteria = criteria or StageGateCriteria()
        self.states: Dict[str, StrategyStageState] = {}
        self.dsr_validator = DeflatedSharpeValidator(num_trials=50, min_dsr_threshold=self.criteria.backtest_min_dsr)
        self.expectancy_opt = ExpectancyOptimizer(min_notional_usd=5.0, micro_balance_usd=30.0)

    def register_strategy(self, strategy_id: str) -> StrategyStageState:
        """Register strategy at initial Stage 1: BACKTEST."""
        if strategy_id not in self.states:
            state = StrategyStageState(strategy_id=strategy_id, current_stage=StrategyStage.BACKTEST)
            state.history.append(f"Registered at Stage 1: BACKTEST")
            self.states[strategy_id] = state
        return self.states[strategy_id]

    def get_state(self, strategy_id: str) -> StrategyStageState:
        if strategy_id not in self.states:
            return self.register_strategy(strategy_id)
        return self.states[strategy_id]

    # ------------------------------------------------------------------
    # Stage 1: Backtesting Evaluation (Data starting from 2024)
    # ------------------------------------------------------------------
    def evaluate_backtest_2024(
        self,
        strategy_id: str,
        trades: List[TradeRecord],
        data_start_date: str = "2024-01-01",
    ) -> Tuple[bool, List[str]]:
        """Evaluate historical backtest covering data starting from 2024."""
        state = self.get_state(strategy_id)
        reasons: List[str] = []

        # Check date constraint
        if data_start_date > self.criteria.backtest_earliest_date:
            reasons.append(
                f"Market data start date ({data_start_date}) is after required starting date ({self.criteria.backtest_earliest_date})"
            )

        n = len(trades)
        if n < self.criteria.backtest_min_trades:
            reasons.append(f"Backtest trades count ({n}) is below required minimum ({self.criteria.backtest_min_trades})")

        # Expectancy & PED evaluation
        exp_eval = self.expectancy_opt.evaluate(trades)
        if exp_eval.expectancy <= 0:
            reasons.append(f"Expectancy (${exp_eval.expectancy:.4f}) is non-positive")
        if exp_eval.profit_factor < self.criteria.backtest_min_profit_factor:
            reasons.append(f"Profit factor ({exp_eval.profit_factor:.2f}) < {self.criteria.backtest_min_profit_factor:.2f}")
        if exp_eval.max_drawdown_pct > self.criteria.backtest_max_dd_pct:
            reasons.append(f"Max Drawdown ({exp_eval.max_drawdown_pct:.1f}%) > {self.criteria.backtest_max_dd_pct:.1f}%")
        if (exp_eval.win_rate * 100.0) < self.criteria.backtest_min_win_rate_pct:
            reasons.append(f"Win rate ({exp_eval.win_rate*100:.1f}%) < {self.criteria.backtest_min_win_rate_pct:.1f}%")

        # Deflated Sharpe Ratio
        returns = [t.pnl_pct for t in trades]
        dsr_rep = self.dsr_validator.audit_backtest(returns)
        if dsr_rep.sharpe_raw < self.criteria.backtest_min_sharpe:
            reasons.append(f"Annualized Sharpe ({dsr_rep.sharpe_raw:.2f}) < {self.criteria.backtest_min_sharpe:.2f}")
        if dsr_rep.dsr < self.criteria.backtest_min_dsr:
            reasons.append(f"Deflated Sharpe ({dsr_rep.dsr:.2f}) < {self.criteria.backtest_min_dsr:.2f} (overfitting risk)")

        passed = len(reasons) == 0
        state.backtest_passed = passed
        state.backtest_metrics = {
            "trades": n,
            "data_start_date": data_start_date,
            "sharpe": dsr_rep.sharpe_raw,
            "dsr": dsr_rep.dsr,
            "expectancy": exp_eval.expectancy,
            "win_rate_pct": exp_eval.win_rate * 100.0,
            "profit_factor": exp_eval.profit_factor,
            "max_dd_pct": exp_eval.max_drawdown_pct,
        }

        if passed:
            state.current_stage = StrategyStage.DEMO
            state.history.append("PASSED Stage 1: BACKTEST (2024+) -> Promoted to Stage 2: DEMO")
            logger.info(f"[STAGE PIPELINE] {strategy_id} PASSED Backtest Gate (2024+). Promoted to DEMO.")
        else:
            state.history.append(f"FAILED Stage 1: BACKTEST: {'; '.join(reasons)}")

        return passed, reasons

    # ------------------------------------------------------------------
    # Stage 2: Demo / Paper Trading Soak
    # ------------------------------------------------------------------
    def record_demo_fill(self, strategy_id: str, pnl: float, fee: float) -> Tuple[bool, str]:
        """Record a paper trading fill and check if Demo gate criteria are met."""
        state = self.get_state(strategy_id)
        if state.current_stage != StrategyStage.DEMO:
            if state.current_stage == StrategyStage.BACKTEST:
                raise StageTransitionError(f"{strategy_id} must pass BACKTEST (Stage 1) before entering DEMO.")

        state.demo_trades_count += 1
        state.demo_pnl += (pnl - fee)
        if pnl > 0:
            state.demo_wins += 1

        win_rate = (state.demo_wins / state.demo_trades_count) * 100.0
        if state.demo_trades_count >= self.criteria.demo_min_trades:
            if win_rate >= self.criteria.demo_min_win_rate_pct and state.demo_pnl > 0:
                state.demo_passed = True
                state.current_stage = StrategyStage.LIVE_PARITY_DEMO
                state.history.append(
                    f"PASSED Stage 2: DEMO ({state.demo_trades_count} trades, {win_rate:.1f}% win) -> Promoted to Stage 3: LIVE_PARITY_DEMO"
                )
                logger.info(f"[STAGE PIPELINE] {strategy_id} PASSED Demo Soak. Promoted to LIVE_PARITY_DEMO.")
                return True, f"Demo Soak Passed ({state.demo_trades_count} trades). Promoted to LIVE-PARITY DEMO."

        return False, f"Demo Soak in progress ({state.demo_trades_count}/{self.criteria.demo_min_trades} trades)."

    # ------------------------------------------------------------------
    # Stage 3: Live-Parity Shadow Demo (Real-Time Live WebSockets)
    # ------------------------------------------------------------------
    def record_live_parity_tick(
        self,
        strategy_id: str,
        latency_us: float,
        cvd_velocity: float,
        order_book_imbalance: float,
        funding_bias: float,
        proposed_notional: float,
        news_blackout: bool = False,
    ) -> Tuple[bool, str]:
        """Verify real-time live-parity shadow tick execution and market sentiment."""
        state = self.get_state(strategy_id)
        if state.current_stage != StrategyStage.LIVE_PARITY_DEMO:
            if state.current_stage in (StrategyStage.BACKTEST, StrategyStage.DEMO):
                raise StageTransitionError(
                    f"{strategy_id} must pass BACKTEST and DEMO before entering LIVE_PARITY_DEMO."
                )

        # 1. C++ Fast Sentiment Computation
        sentiment = compute_sentiment_score_fast(
            cvd_velocity, order_book_imbalance, funding_bias, news_blackout
        )

        # 2. Check Min Notional Rule ($5.00 Binance)
        if proposed_notional < self.criteria.live_parity_min_notional_usd:
            return False, f"Violated exchange min notional: ${proposed_notional:.2f} < ${self.criteria.live_parity_min_notional_usd:.2f}"

        state.live_parity_ticks_count += 1
        state.live_parity_latencies.append(latency_us)
        state.live_parity_sentiments.append(sentiment)

        # Check gate criteria
        if state.live_parity_ticks_count >= self.criteria.live_parity_min_ticks:
            avg_lat = sum(state.live_parity_latencies) / len(state.live_parity_latencies)
            avg_sent = sum(state.live_parity_sentiments) / len(state.live_parity_sentiments)

            if avg_lat <= self.criteria.live_parity_max_latency_us and avg_sent >= self.criteria.live_parity_min_sentiment:
                state.live_parity_passed = True
                state.history.append(
                    f"PASSED Stage 3: LIVE_PARITY_DEMO (Avg Latency: {avg_lat:.2f}us, Sentiment: {avg_sent:+.2f}). Ready for LIVE_ACCOUNT."
                )
                logger.info(f"[STAGE PIPELINE] {strategy_id} PASSED Live-Parity Demo. Ready for LIVE.")
                return True, "Live-Parity Shadow Demo Verified. Ready for Operator Live Promotion."

        return False, f"Live-Parity soak in progress ({state.live_parity_ticks_count}/{self.criteria.live_parity_min_ticks} ticks)."

    # ------------------------------------------------------------------
    # Stage 4: Live Account Promotion
    # ------------------------------------------------------------------
    def promote_to_live_account(
        self,
        strategy_id: str,
        operator_confirmed: bool = True,
        account_equity: float = 30.0,
    ) -> Tuple[bool, str]:
        """Final promotion gate to real capital execution."""
        state = self.get_state(strategy_id)

        # Strict Progression Invariant Check: CANNOT skip any stage
        if not state.backtest_passed:
            return False, "Live promotion rejected: Strategy has not passed Stage 1 (BACKTEST from 2024)."
        if not state.demo_passed:
            return False, "Live promotion rejected: Strategy has not passed Stage 2 (DEMO soak)."
        if not state.live_parity_passed:
            return False, "Live promotion rejected: Strategy has not passed Stage 3 (LIVE_PARITY_DEMO)."
        if not operator_confirmed:
            return False, "Live promotion rejected: Operator manual confirmation is strictly required."
        if account_equity < self.criteria.account_equity_floor_usd:
            return False, f"Live promotion rejected: Account equity (${account_equity:.2f}) is below minimum floor (${self.criteria.account_equity_floor_usd:.2f})."

        state.current_stage = StrategyStage.LIVE_ACCOUNT
        state.live_account_approved = True
        state.history.append("PROMOTED TO STAGE 4: LIVE ACCOUNT (Real Capital Active)")
        logger.warning(f"[STAGE PIPELINE] {strategy_id} ACTIVATED FOR LIVE CAPITAL EXECUTION!")

        return True, f"Strategy '{strategy_id}' successfully promoted to LIVE ACCOUNT execution."

    def validate_pre_trade_security(
        self,
        strategy_id: str,
        account_equity: float,
        proposed_notional: float,
        proposed_price: float,
        stop_loss_price: float,
    ) -> Tuple[bool, str]:
        """Pre-trade hardware gate called immediately before order dispatch."""
        state = self.get_state(strategy_id)
        stage_num = 4 if state.current_stage == StrategyStage.LIVE_ACCOUNT else (
            3 if state.current_stage == StrategyStage.LIVE_PARITY_DEMO else (
                2 if state.current_stage == StrategyStage.DEMO else 1
            )
        )

        ok, allowed_notional = portfolio_security_gate_fast(
            account_equity=account_equity,
            order_notional=proposed_notional,
            proposed_price=proposed_price,
            stop_loss_price=stop_loss_price,
            strategy_stage=stage_num,
        )

        if not ok:
            return False, f"Pre-trade Security Gate blocked order: Stage={state.current_stage.value}, Notional=${proposed_notional:.2f}"
        return True, f"Security Gate Approved (Allowed: ${allowed_notional:.2f})"
