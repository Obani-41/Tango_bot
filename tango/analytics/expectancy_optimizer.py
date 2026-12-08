"""Tango Analytics: Statistical Expectancy & Profit-to-Estimated-Drawdown (PED) Optimizer.

Inspired by ssssi/freqtrade_strs (ExpectancyHyperOptLoss and PEDHyperOptLoss).
Evaluates strategy performance using Van Tharp mathematical expectancy and tail risk drawdown,
specifically engineered to validate viability on micro-capital accounts ($30 starting balance).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class TradeRecord:
    """Historical or simulated executed trade result."""
    trade_id: str
    entry_price: float
    exit_price: float
    quantity: float
    side: str  # "buy" / "sell" / "long" / "short"
    pnl: float
    pnl_pct: float
    fee_paid: float
    duration_seconds: float
    max_adverse_excursion: float = 0.0  # Max unfavorable drawdown during trade


@dataclass
class ExpectancyEvaluation:
    """Detailed statistical breakdown of trading expectancy and drawdown."""
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    loss_rate: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    expectancy: float
    expectancy_ratio: float
    net_pnl: float
    max_drawdown: float
    max_drawdown_pct: float
    ped_ratio: float  # Profit to Estimated Drawdown
    is_micro_viable: bool
    rejection_reason: Optional[str] = None


class ExpectancyOptimizer:
    """Optimizes and evaluates strategies against mathematical expectancy and micro-account constraints."""

    def __init__(
        self,
        min_notional_usd: float = 5.0,
        micro_balance_usd: float = 30.0,
        max_drawdown_limit_pct: float = 20.0,
        min_trades_required: int = 5,
    ) -> None:
        self.min_notional_usd = min_notional_usd
        self.micro_balance_usd = micro_balance_usd
        self.max_drawdown_limit_pct = max_drawdown_limit_pct
        self.min_trades_required = min_trades_required

    def evaluate(self, trades: List[TradeRecord]) -> ExpectancyEvaluation:
        """Compute full statistical expectancy and viability metrics for a trade sequence."""
        n = len(trades)
        if n == 0:
            return ExpectancyEvaluation(
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0.0,
                loss_rate=0.0,
                avg_win=0.0,
                avg_loss=0.0,
                profit_factor=0.0,
                expectancy=0.0,
                expectancy_ratio=0.0,
                net_pnl=0.0,
                max_drawdown=0.0,
                max_drawdown_pct=0.0,
                ped_ratio=0.0,
                is_micro_viable=False,
                rejection_reason="No trades recorded in evaluation period",
            )

        wins = [t.pnl for t in trades if t.pnl > 0]
        losses = [abs(t.pnl) for t in trades if t.pnl < 0]
        win_count = len(wins)
        loss_count = len(losses)

        win_rate = win_count / n
        loss_rate = loss_count / n

        avg_win = (sum(wins) / win_count) if win_count > 0 else 0.0
        avg_loss = (sum(losses) / loss_count) if loss_count > 0 else 0.0

        total_gain = sum(wins)
        total_loss = sum(losses)
        profit_factor = (total_gain / total_loss) if total_loss > 1e-8 else (99.0 if total_gain > 0 else 0.0)

        # Van Tharp Expectancy: E = (WinRate * AvgWin) - (LossRate * AvgLoss)
        expectancy = (win_rate * avg_win) - (loss_rate * avg_loss)
        expectancy_ratio = (expectancy / avg_loss) if avg_loss > 1e-8 else (1.0 if expectancy > 0 else 0.0)

        # Calculate equity curve and maximum drawdown
        cum_equity = self.micro_balance_usd
        peak_equity = cum_equity
        max_dd = 0.0
        max_dd_pct = 0.0

        for t in trades:
            cum_equity += t.pnl - t.fee_paid
            if cum_equity > peak_equity:
                peak_equity = cum_equity
            dd = peak_equity - cum_equity
            dd_pct = (dd / peak_equity) * 100.0 if peak_equity > 0 else 0.0
            if dd > max_dd:
                max_dd = dd
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct

        net_pnl = cum_equity - self.micro_balance_usd
        ped_ratio = (net_pnl / max_dd) if max_dd > 1e-6 else (net_pnl if net_pnl > 0 else 0.0)

        # Micro-Capital Viability Validation
        is_viable = True
        reason = None

        if n < self.min_trades_required:
            is_viable = False
            reason = f"Trade count ({n}) below minimum statistical sample ({self.min_trades_required})"
        elif expectancy <= 0:
            is_viable = False
            reason = f"Negative or zero mathematical expectancy ({expectancy:.4f})"
        elif max_dd_pct > self.max_drawdown_limit_pct:
            is_viable = False
            reason = f"Max drawdown ({max_dd_pct:.1f}%) exceeds account safety limit ({self.max_drawdown_limit_pct:.1f}%)"
        else:
            # Check notional sizes of trades
            for t in trades:
                notional = t.entry_price * t.quantity
                if notional < (self.min_notional_usd * 0.99):
                    is_viable = False
                    reason = f"Trade size ${notional:.2f} violates exchange minimum notional (${self.min_notional_usd:.2f})"
                    break

        return ExpectancyEvaluation(
            total_trades=n,
            winning_trades=win_count,
            losing_trades=loss_count,
            win_rate=round(win_rate, 4),
            loss_rate=round(loss_rate, 4),
            avg_win=round(avg_win, 4),
            avg_loss=round(avg_loss, 4),
            profit_factor=round(profit_factor, 2),
            expectancy=round(expectancy, 4),
            expectancy_ratio=round(expectancy_ratio, 3),
            net_pnl=round(net_pnl, 4),
            max_drawdown=round(max_dd, 4),
            max_drawdown_pct=round(max_dd_pct, 2),
            ped_ratio=round(ped_ratio, 2),
            is_micro_viable=is_viable,
            rejection_reason=reason,
        )

    def compute_hyperopt_loss(self, trades: List[TradeRecord], mode: str = "expectancy") -> float:
        """Calculate optimization loss value (lower is better, suitable for minimization optimizers)."""
        metrics = self.evaluate(trades)
        if not metrics.is_micro_viable:
            # Penalize heavily for unviable configurations
            return 1000.0 + metrics.max_drawdown_pct

        if mode == "expectancy":
            # Loss = -Expectancy (with drawdown penalty)
            loss = -(metrics.expectancy * 100.0) + (metrics.max_drawdown_pct * 0.5)
            return round(loss, 4)
        elif mode == "ped":
            # Loss = -PED
            return round(-max(-100.0, metrics.ped_ratio), 4)
        else:
            return round(-metrics.net_pnl, 4)
