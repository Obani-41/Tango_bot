"""Unit and integration tests for the 4-Stage Strategy Promotion Pipeline & C++ Security Gates."""

import pytest
from tango.pipeline.strategy_stage_pipeline import (
    StrategyStagePipeline,
    StrategyStage,
    StageGateCriteria,
    StageTransitionError,
)
from tango.analytics.expectancy_optimizer import TradeRecord
from tango.core.fast_core import (
    compute_sentiment_score_fast,
    portfolio_security_gate_fast,
    compute_micro_alphas_fast,
)


def test_stage_pipeline_initialization():
    pipeline = StrategyStagePipeline()
    state = pipeline.register_strategy("strat_obi_scalper")

    assert state.strategy_id == "strat_obi_scalper"
    assert state.current_stage == StrategyStage.BACKTEST
    assert not state.backtest_passed
    assert not state.demo_passed
    assert not state.live_parity_passed
    assert not state.live_account_approved


def test_stage_pipeline_illegal_jump_to_live():
    pipeline = StrategyStagePipeline()
    pipeline.register_strategy("strat_hasty")

    # Cannot jump to live without passing backtest, demo, and live-parity demo
    ok, msg = pipeline.promote_to_live_account("strat_hasty", operator_confirmed=True)
    assert ok is False
    assert "Strategy has not passed Stage 1 (BACKTEST from 2024)" in msg

    # Cannot record demo fills before passing backtest
    with pytest.raises(StageTransitionError):
        pipeline.record_demo_fill("strat_hasty", 1.0, 0.01)

    # Cannot record live-parity ticks before passing demo
    with pytest.raises(StageTransitionError):
        pipeline.record_live_parity_tick("strat_hasty", 12.0, 0.5, 0.2, 0.1, 6.0)


def test_full_four_stage_progression_lifecycle():
    pipeline = StrategyStagePipeline()
    strat_id = "strat_disciplined_scalper"
    pipeline.register_strategy(strat_id)

    # -------------------------------------------------------------
    # 1. Stage 1: BACKTEST (Market Data starting from 2024-01-01)
    # -------------------------------------------------------------
    # Generate 35 profitable trade records starting from 2024
    backtest_trades = []
    for i in range(35):
        is_win = (i % 4 != 0)  # 75% win rate
        pnl = 0.50 if is_win else -0.20
        backtest_trades.append(
            TradeRecord(
                trade_id=f"bt_{i}",
                entry_price=50000.0,
                exit_price=50500.0 if is_win else 49800.0,
                quantity=0.00012,  # $6.00 notional
                side="buy",
                pnl=pnl,
                pnl_pct=pnl / 6.0,
                fee_paid=0.006,
                duration_seconds=60.0,
            )
        )

    passed_bt, reasons = pipeline.evaluate_backtest_2024(
        strategy_id=strat_id,
        trades=backtest_trades,
        data_start_date="2024-01-01",
    )
    assert passed_bt is True, f"Backtest failed with: {reasons}"
    state = pipeline.get_state(strat_id)
    assert state.backtest_passed is True
    assert state.current_stage == StrategyStage.DEMO

    # -------------------------------------------------------------
    # 2. Stage 2: DEMO (Paper Trading Soak)
    # -------------------------------------------------------------
    # Record 25 demo fills (20 wins, 5 losses)
    for i in range(25):
        pnl = 0.40 if (i % 5 != 0) else -0.15
        passed_demo, msg = pipeline.record_demo_fill(strat_id, pnl=pnl, fee=0.005)

    assert passed_demo is True
    assert state.demo_passed is True
    assert state.current_stage == StrategyStage.LIVE_PARITY_DEMO

    # -------------------------------------------------------------
    # 3. Stage 3: LIVE_PARITY_DEMO (Shadow WebSockets)
    # -------------------------------------------------------------
    # Record 50 shadow ticks with sub-25us latency and positive sentiment
    for i in range(50):
        passed_parity, msg = pipeline.record_live_parity_tick(
            strategy_id=strat_id,
            latency_us=14.5,
            cvd_velocity=0.8,
            order_book_imbalance=0.35,
            funding_bias=0.05,
            proposed_notional=6.0,
            news_blackout=False,
        )

    assert passed_parity is True
    assert state.live_parity_passed is True

    # -------------------------------------------------------------
    # 4. Stage 4: LIVE ACCOUNT
    # -------------------------------------------------------------
    # Promote to live account with operator confirmation
    ok_live, msg_live = pipeline.promote_to_live_account(strat_id, operator_confirmed=True, account_equity=30.0)
    assert ok_live is True
    assert state.current_stage == StrategyStage.LIVE_ACCOUNT
    assert state.live_account_approved is True

    # Pre-trade security gate validation for Live Stage
    approved, sec_msg = pipeline.validate_pre_trade_security(
        strategy_id=strat_id,
        account_equity=30.0,
        proposed_notional=6.0,
        proposed_price=50000.0,
        stop_loss_price=49800.0,  # $0.024 risk < $0.60 ceiling
    )
    assert approved is True
    assert "Security Gate Approved" in sec_msg


def test_cpp_security_gate_enforcement():
    # Min notional rejection (< $5.00)
    ok, _ = portfolio_security_gate_fast(30.0, 4.50, 100.0, 99.0, strategy_stage=4)
    assert ok is False

    # Overleveraged order (> 90% of account equity)
    ok_lev, _ = portfolio_security_gate_fast(30.0, 28.50, 100.0, 99.0, strategy_stage=4)
    assert ok_lev is False

    # Risk-per-trade exceeded (> 2% account equity, i.e. > $0.60 on $30)
    # Stop loss is 10% away on a $10 notional = $1.00 risk > $0.60
    ok_risk, _ = portfolio_security_gate_fast(30.0, 10.0, 100.0, 90.0, strategy_stage=4)
    assert ok_risk is False

    # Valid micro-capital order ($6 notional, 0.5% stop loss = $0.03 risk)
    ok_valid, notional = portfolio_security_gate_fast(30.0, 6.0, 100.0, 99.5, strategy_stage=4)
    assert ok_valid is True
    assert notional == 6.0


def test_cpp_sentiment_decision_gate():
    # Normal positive order flow sentiment
    s_pos = compute_sentiment_score_fast(1.5, 0.4, 0.2, news_blackout_active=False)
    assert s_pos > 0.3

    # Negative hostile order flow sentiment
    s_neg = compute_sentiment_score_fast(-2.0, -0.6, -0.4, news_blackout_active=False)
    assert s_neg < -0.3

    # Red-folder high impact news blackout (CPI / NFP)
    s_freeze = compute_sentiment_score_fast(2.0, 0.8, 0.5, news_blackout_active=True)
    assert s_freeze == -1.0
