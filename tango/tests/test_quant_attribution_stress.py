"""
Unit and Integration Tests for Package 37:
Advanced Quantitative Attribution & Stochastic Stress Testing
"""

import subprocess
import pytest
import numpy as np
from tango.core.fast_core import (
    pnl_waterfall_decompose,
    CounterfactualShadowLogger,
    copula_tail_stress_simulate,
    deflated_sharpe_ratio,
)


def test_pnl_waterfall_reconciliation_zero_discrepancy():
    """Verify that net PnL decomposes cleanly into 5 orthogonal buckets
    with zero reconciliation discrepancy."""
    trades = [
        # Passive Maker BUY: captures 10 USD spread, earns 500 USD alpha, -1.50 rebate
        {
            "trade_id": 1,
            "side": "BUY",
            "is_maker": True,
            "price": 59990.0,
            "quantity": 1.0,
            "arrival_mid": 60000.0,
            "exit_mid": 60500.0,
            "fee_usd": -1.50,
        },
        # Aggressive Taker SELL: incurs 10 USD slippage, earns 400 USD alpha, 12.00 fee
        {
            "trade_id": 2,
            "side": "SELL",
            "is_maker": False,
            "price": 60490.0,
            "quantity": 1.0,
            "arrival_mid": 60500.0,
            "exit_mid": 60100.0,
            "fee_usd": 12.00,
        },
        # Passive Maker SELL: captures 5 USD spread, loses 50 USD alpha, -0.75 rebate
        {
            "trade_id": 3,
            "side": "SELL",
            "is_maker": True,
            "price": 60105.0,
            "quantity": 1.0,
            "arrival_mid": 60100.0,
            "exit_mid": 60150.0,
            "fee_usd": -0.75,
        },
        # Aggressive Taker BUY: incurs 15 USD slippage, loses 100 USD alpha, 10.00 fee
        {
            "trade_id": 4,
            "side": "BUY",
            "is_maker": False,
            "price": 60165.0,
            "quantity": 1.0,
            "arrival_mid": 60150.0,
            "exit_mid": 60050.0,
            "fee_usd": 10.00,
        },
    ]

    total_funding = 35.00  # 35 USD earned in perpetual funding carry

    res = pnl_waterfall_decompose(trades, total_funding_usd=total_funding)

    alpha = res["gross_signal_alpha_usd"]
    spread = res["bid_ask_spread_capture_usd"]
    slippage = res["market_impact_slippage_usd"]
    fees = res["net_exchange_fees_usd"]
    funding = res["funding_carry_usd"]
    net_pnl = res["net_realized_pnl_usd"]
    disc = res["reconciliation_discrepancy_usd"]

    # Theoretical values:
    # Alpha: +500 (trade 1) + 400 (trade 2) - 50 (trade 3) - 100 (trade 4) = +750 USD
    assert pytest.approx(alpha, abs=1e-3) == 750.0
    # Spread capture: 10 (trade 1) + 5 (trade 3) = 15 USD
    assert pytest.approx(spread, abs=1e-3) == 15.0
    # Slippage: 10 (trade 2) + 15 (trade 4) = 25 USD
    assert pytest.approx(slippage, abs=1e-3) == 25.0
    # Fees: -1.50 + 12.00 - 0.75 + 10.00 = 19.75 USD
    assert pytest.approx(fees, abs=1e-3) == 19.75
    # Funding: 35.00 USD
    assert pytest.approx(funding, abs=1e-3) == 35.00

    # Net PnL = 750 + 15 - 25 - 19.75 + 35 = 755.25 USD
    assert pytest.approx(net_pnl, abs=1e-3) == 755.25

    # Reconciliation identity: must hold with zero discrepancy
    reconciled_sum = alpha + spread - slippage - fees + funding
    assert pytest.approx(net_pnl, abs=1e-5) == reconciled_sum
    assert pytest.approx(disc, abs=1e-5) == 0.0


def test_pnl_waterfall_empty_trades():
    """Verify safe fallback on empty trade record array."""
    res = pnl_waterfall_decompose([], total_funding_usd=50.0)
    assert res["gross_signal_alpha_usd"] == 0.0
    assert res["bid_ask_spread_capture_usd"] == 0.0
    assert res["market_impact_slippage_usd"] == 0.0
    assert res["net_exchange_fees_usd"] == 0.0
    assert res["funding_carry_usd"] == 50.0
    assert res["net_realized_pnl_usd"] == 50.0
    assert res["reconciliation_discrepancy_usd"] == 0.0


def test_counterfactual_shadow_opportunity_cost_logger():
    """Verify shadow logger tracking of rejected quotes over delta_t = 5s."""
    logger = CounterfactualShadowLogger()

    # 1. Toxic flow avoided: Buy order rejected at 60,000, 5s mid fell to 59,500 (saved $500)
    logger.record_event(
        event_id=1, strategy_id=101, side=1, rejected_price=60000.0,
        quantity=1.0, rejection_ts_ns=1_000_000_000, mid_5s_later=59500.0,
        reason="SPREAD_GATE_WIDENED"
    )

    # 2. Toxic flow avoided: Sell order rejected at 60,000, 5s mid rallied to 60,600 (saved $600)
    logger.record_event(
        event_id=2, strategy_id=101, side=-1, rejected_price=60000.0,
        quantity=1.0, rejection_ts_ns=1_005_000_000, mid_5s_later=60600.0,
        reason="VOLATILITY_BURST"
    )

    # 3. Profitable flow choked: Buy order rejected at 60,000, 5s mid rallied to 60,400 (choked $400)
    logger.record_event(
        event_id=3, strategy_id=101, side=1, rejected_price=60000.0,
        quantity=1.0, rejection_ts_ns=1_010_000_000, mid_5s_later=60400.0,
        reason="LIMIT_MISSED_1_TICK"
    )

    summary = logger.get_summary()

    assert summary["total_rejections_tracked"] == 3
    assert summary["toxic_fills_avoided"] == 2
    assert summary["profitable_trades_choked"] == 1
    assert pytest.approx(summary["capital_loss_avoided_usd"], abs=1e-3) == 1100.0
    assert pytest.approx(summary["missed_profit_choked_usd"], abs=1e-3) == 400.0
    # Net benefit: 1100 avoided - 400 choked = +700 USD
    assert pytest.approx(summary["net_filter_benefit_usd"], abs=1e-3) == 700.0
    assert "PASS" in summary["diagnostic"]


def test_copula_tail_stress_and_cvar_haircut():
    """Verify lower tail dependence lambda_L, crash correlation rho -> 0.95-1.0,
    and CVaR sizing haircuts across 5 correlated crypto assets."""
    np.random.seed(42)
    num_assets = 5
    num_obs = 300

    # Simulate normal returns with periodic joint crash days
    returns = np.zeros((num_assets, num_obs), dtype=np.float64)
    for t in range(num_obs):
        is_crash = (np.random.rand() < 0.07)  # 7% joint crash probability
        market_shock = -0.09 if is_crash else np.random.normal(0.0005, 0.012)
        for i in range(num_assets):
            returns[i, t] = market_shock + np.random.normal(0.0, 0.010)

    res = copula_tail_stress_simulate(returns, gross_notional_usd=2_000_000.0, lower_quantile=0.05)

    assert 0.20 <= res["pearson_avg"] <= 0.90
    assert res["lower_tail_dependence_lambda"] > 0.50
    assert res["crash_correlation_stressed"] >= 0.90
    # Tail CVaR must strictly exceed normal parametric VaR due to fat tail crash co-movements
    assert res["copula_tail_cvar_usd"] > res["normal_portfolio_var_usd"]
    # Haircut multiplier scales aggregate notional down
    assert 0.10 <= res["haircut_multiplier"] <= 1.0


def test_deflated_sharpe_ratio_multiple_testing():
    """Verify Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio against overfitting."""
    # 1. Clean strategy (N=1 trial, SR=2.5): statistically significant
    res1 = deflated_sharpe_ratio(observed_sharpe=2.5, num_trials=1, num_obs=252, skewness=-0.2, kurtosis=3.5)
    assert res1["is_statistically_significant"] is True
    assert res1["deflated_sharpe_ratio"] > 0.95
    assert res1["expected_max_null_sharpe"] == 0.0

    # 2. Overfitted strategy (N=5000 trials, SR=1.4): fails multiple-testing haircut
    res2 = deflated_sharpe_ratio(observed_sharpe=1.4, num_trials=5000, num_obs=252, skewness=-0.5, kurtosis=5.0)
    assert res2["is_statistically_significant"] is False
    assert res2["deflated_sharpe_ratio"] < 0.95
    assert res2["expected_max_null_sharpe"] > 3.0

    # 3. Robust high-alpha strategy (N=100 trials, SR=3.5): easily passes multiple-testing haircut
    res3 = deflated_sharpe_ratio(observed_sharpe=3.5, num_trials=100, num_obs=504, skewness=-0.2, kurtosis=4.0)
    assert res3["is_statistically_significant"] is True
    assert res3["deflated_sharpe_ratio"] >= 0.95


def test_native_binary_execution():
    """Verify that the C++ native test binary runs and passes all assertions."""
    cmd = ["/home/user/tango/cpp/test_quant_attribution_stress"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert proc.returncode == 0
    assert "ALL PACKAGE 37 NATIVE TESTS PASSED WITH 100% INTEGRITY!" in proc.stdout
