"""Unit tests for ExpectancyOptimizer (Upgrade Package 3)."""

import pytest
from tango.analytics.expectancy_optimizer import ExpectancyOptimizer, TradeRecord


def test_expectancy_optimizer_empty():
    opt = ExpectancyOptimizer()
    eval_res = opt.evaluate([])
    assert eval_res.total_trades == 0
    assert not eval_res.is_micro_viable
    assert opt.compute_hyperopt_loss([]) >= 1000.0


def test_expectancy_optimizer_profitable_viable():
    opt = ExpectancyOptimizer(min_notional_usd=5.0, micro_balance_usd=30.0, max_drawdown_limit_pct=15.0)

    # 10 trades: 7 wins of +$0.50, 3 losses of -$0.20 on $6.00 notional (BTC/USDT)
    trades = []
    for i in range(10):
        is_win = (i < 7)
        pnl = 0.50 if is_win else -0.20
        trades.append(
            TradeRecord(
                trade_id=f"t_{i}",
                entry_price=50000.0,
                exit_price=50500.0 if is_win else 49800.0,
                quantity=0.00012,  # 50,000 * 0.00012 = $6.00 notional
                side="buy",
                pnl=pnl,
                pnl_pct=pnl / 6.0,
                fee_paid=0.01,
                duration_seconds=45.0,
            )
        )

    res = opt.evaluate(trades)
    assert res.total_trades == 10
    assert res.winning_trades == 7
    assert res.losing_trades == 3
    assert res.win_rate == 0.70
    assert res.expectancy > 0.20
    assert res.is_micro_viable is True
    assert res.ped_ratio > 0.0

    loss = opt.compute_hyperopt_loss(trades, mode="expectancy")
    assert loss < 0.0  # Favorable negative loss


def test_expectancy_optimizer_rejection_min_notional():
    opt = ExpectancyOptimizer(min_notional_usd=5.0)

    # Trades with only $2.00 notional (violating exchange min notional)
    trades = [
        TradeRecord(
            trade_id=f"t_{i}",
            entry_price=100.0,
            exit_price=110.0,
            quantity=0.02,  # $2.00 notional < $5.00
            side="buy",
            pnl=0.20,
            pnl_pct=0.10,
            fee_paid=0.001,
            duration_seconds=10.0,
        )
        for i in range(10)
    ]

    res = opt.evaluate(trades)
    assert not res.is_micro_viable
    assert "violates exchange minimum notional" in res.rejection_reason
