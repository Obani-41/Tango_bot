"""
Unit & Integration Tests for Features Adapted from OctoBot
=========================================================
Tests:
1. EvaluatorConsensusMatrix: weighted multi-evaluator scoring, quorum verification, threshold gating.
2. MicroPortfolioRebalancer: target weight drift detection, sell-first sequencing, min notional gating.
3. SmartDcaStepEngine: volatility dip spacing, geometric capital rungs, position VWAP lowering, profit exit.
4. MarketAnomalyDetector: flash crash displacement, spread blowout, anomaly circuit breaker and recovery.
"""

from decimal import Decimal
import pytest
import time

from tango.pipeline.evaluator_consensus_matrix import EvaluatorConsensusMatrix
from tango.risk.micro_portfolio_rebalancer import MicroPortfolioRebalancer
from tango.strategies.smart_dca_engine import SmartDcaStepEngine
from tango.risk.market_anomaly_detector import MarketAnomalyDetector


def test_evaluator_consensus_matrix():
    matrix = EvaluatorConsensusMatrix(
        long_threshold=0.60,
        short_threshold=-0.60,
        score_ttl_sec=10.0,
    )

    # 1. Register 4 evaluators
    matrix.register_evaluator("obi", weight=1.5)
    matrix.register_evaluator("cvd", weight=1.0)
    matrix.register_evaluator("spread", weight=0.5)
    matrix.register_evaluator("momentum", weight=1.0)

    t0 = 1000.0

    # 2. Insufficient quorum (only 1 evaluator reports out of 4 -> 25% < 50%)
    matrix.set_score("obi", 0.9, timestamp=t0)
    res_quorum = matrix.calculate_consensus(min_quorum_pct=0.5, current_timestamp=t0)
    assert not res_quorum["quorum_met"]
    assert res_quorum["direction"] == "NEUTRAL"

    # 3. Strong Bullish Consensus (all 4 report positive)
    matrix.set_score("cvd", 0.8, timestamp=t0)
    matrix.set_score("spread", 0.6, timestamp=t0)
    matrix.set_score("momentum", 0.7, timestamp=t0)
    # Weighted: (1.5*0.9 + 1.0*0.8 + 0.5*0.6 + 1.0*0.7) / (1.5 + 1.0 + 0.5 + 1.0)
    # = (1.35 + 0.8 + 0.3 + 0.7) / 4.0 = 3.15 / 4.0 = 0.7875
    res_bull = matrix.calculate_consensus(min_quorum_pct=0.5, current_timestamp=t0)
    assert res_bull["quorum_met"]
    assert res_bull["consensus_score"] == 0.7875
    assert res_bull["direction"] == "LONG"

    # 4. Bearish Consensus
    matrix.set_score("obi", -0.8, timestamp=t0 + 2.0)
    matrix.set_score("cvd", -0.7, timestamp=t0 + 2.0)
    matrix.set_score("spread", -0.5, timestamp=t0 + 2.0)
    matrix.set_score("momentum", -0.8, timestamp=t0 + 2.0)
    res_bear = matrix.calculate_consensus(min_quorum_pct=0.5, current_timestamp=t0 + 2.0)
    assert res_bear["consensus_score"] < -0.60
    assert res_bear["direction"] == "SHORT"

    # 5. Conflicting neutral signals
    matrix.set_score("obi", 0.8, timestamp=t0 + 3.0)
    matrix.set_score("cvd", -0.8, timestamp=t0 + 3.0)
    matrix.set_score("spread", 0.0, timestamp=t0 + 3.0)
    matrix.set_score("momentum", 0.0, timestamp=t0 + 3.0)
    res_neutral = matrix.calculate_consensus(min_quorum_pct=0.5, current_timestamp=t0 + 3.0)
    assert res_neutral["direction"] == "NEUTRAL"

    # 6. Score TTL expiration (advance time past 10s)
    res_expired = matrix.calculate_consensus(min_quorum_pct=0.5, current_timestamp=t0 + 20.0)
    assert not res_expired["quorum_met"]


def test_micro_portfolio_rebalancer():
    # 40% BTC, 30% ETH, 30% USDT
    target_weights = {
        "BTC": Decimal("0.40"),
        "ETH": Decimal("0.30"),
        "USDT": Decimal("0.30"),
    }
    rebalancer = MicroPortfolioRebalancer(
        target_weights=target_weights,
        quote_currency="USDT",
        min_trade_notional=Decimal("5.00"),  # $5 min notional
        min_drift_pct=Decimal("0.05"),       # 5% drift required
    )

    # Current Portfolio total = $100.00
    # BTC: 0.00091667 BTC @ 60,000 = $55.00 (Current = 55%, Target = 40%, Drift = +15%) -> Overweight by $15
    # ETH: 0.00666667 ETH @ 3,000 = $20.00 (Current = 20%, Target = 30%, Drift = -10%) -> Underweight by $10
    # USDT: $25.00 (Current = 25%, Target = 30%, Drift = -5%)
    holdings = {
        "BTC": Decimal("0.000917"),
        "ETH": Decimal("0.006667"),
        "USDT": Decimal("25.00"),
    }
    prices = {
        "BTC": Decimal("60000.00"),
        "ETH": Decimal("3000.00"),
    }

    plan = rebalancer.calculate_rebalance(current_holdings=holdings, current_prices=prices)
    assert plan["rebalance_required"]
    orders = plan["orders"]
    assert len(orders) == 2

    # SELL order must come FIRST (order sequencing to liberate cash)
    assert orders[0]["side"] == "SELL"
    assert orders[0]["asset"] == "BTC"
    assert orders[0]["notional"] >= Decimal("14.00")

    # BUY order comes second
    assert orders[1]["side"] == "BUY"
    assert orders[1]["asset"] == "ETH"
    assert orders[1]["notional"] >= Decimal("9.00")

    # Min notional test: small drift under $5.00 min notional
    tiny_holdings = {
        "BTC": Decimal("0.000683"),  # ~$41.00 (target $40.00, diff $1.00 < $5.00)
        "ETH": Decimal("0.009667"),  # ~$29.00 (target $30.00, diff $1.00 < $5.00)
        "USDT": Decimal("30.00"),
    }
    plan_tiny = rebalancer.calculate_rebalance(current_holdings=tiny_holdings, current_prices=prices)
    # Drift notional is too small, no orders emitted
    assert not plan_tiny["rebalance_required"]
    assert len(plan_tiny["orders"]) == 0


def test_smart_dca_engine():
    engine = SmartDcaStepEngine(
        symbol="BTC/USDT",
        total_budget=Decimal("30.00"),
        rung_allocations=[Decimal("6.00"), Decimal("9.00"), Decimal("15.00")],
        take_profit_bps=Decimal("20.0"),  # +20 bps
    )

    ref_price = Decimal("60000.00")
    plan = engine.initialize_plan(reference_price=ref_price, step_drop_pct=Decimal("0.015"))
    assert len(plan) == 3

    # Rung 0: 60,000 * (1 - 0.015*1) = 59,100
    assert plan[0]["target_price"] == Decimal("59100.00")
    assert plan[0]["notional"] == Decimal("6.00")

    # Rung 1: 60,000 * (1 - 0.015*2) = 58,200
    assert plan[1]["target_price"] == Decimal("58200.00")
    assert plan[1]["notional"] == Decimal("9.00")

    # Rung 2: 60,000 * (1 - 0.015*3) = 57,300
    assert plan[2]["target_price"] == Decimal("57300.00")
    assert plan[2]["notional"] == Decimal("15.00")

    # 1. Fill Rung 0
    vwap_1 = engine.on_rung_filled(rung_index=0, fill_price=Decimal("59100.00"), fill_qty=plan[0]["quantity"])
    assert vwap_1 == Decimal("59100.00")

    # 2. Fill Rung 1 -> VWAP lowers
    vwap_2 = engine.on_rung_filled(rung_index=1, fill_price=Decimal("58200.00"), fill_qty=plan[1]["quantity"])
    assert vwap_2 < vwap_1
    assert vwap_2 == Decimal("58557.20")  # Weighted average

    # 3. Fill Rung 2 -> VWAP lowers further
    vwap_3 = engine.on_rung_filled(rung_index=2, fill_price=Decimal("57300.00"), fill_qty=plan[2]["quantity"])
    assert vwap_3 < vwap_2
    assert vwap_3 == Decimal("57922.54")

    # 4. Check Take Profit at VWAP + 25 bps (57,919.85 * 1.0025 = ~58,064.65)
    tp_reached, pnl_bps = engine.check_take_profit(Decimal("58100.00"))
    assert tp_reached
    assert pnl_bps > Decimal("20.0")


def test_market_anomaly_detector():
    detector = MarketAnomalyDetector(
        symbol="BTC/USDT",
        max_displacement_pct=Decimal("0.02"),  # 2% max move in 5s
        window_sec=5.0,
        max_spread_ratio=Decimal("0.005"),     # 50 bps max spread
        halt_cooldown_sec=30.0,
    )

    t0 = 2000.0
    mid = Decimal("60000.00")

    # 1. Normal market update
    is_anomaly, reason = detector.update(
        price=mid,
        bid=Decimal("59995.00"),
        ask=Decimal("60005.00"),
        timestamp=t0,
    )
    assert not is_anomaly
    assert not detector.is_halted(timestamp=t0)

    # 2. Test Spread Blowout (bid=59,700, ask=60,100 -> spread = 400 / 60100 = 66.5 bps > 50 bps)
    is_blowout, reason_blowout = detector.update(
        price=mid,
        bid=Decimal("59700.00"),
        ask=Decimal("60100.00"),
        timestamp=t0 + 1.0,
    )
    assert is_blowout
    assert "SPREAD_BLOWOUT" in reason_blowout
    assert detector.is_halted(timestamp=t0 + 1.0)

    # Reset
    detector.reset()
    assert not detector.is_halted()

    # 3. Test Flash Crash Displacement (drops from 60,000 to 58,500 = 2.5% in 2 seconds)
    detector.update(price=Decimal("60000.00"), bid=Decimal("59995.00"), ask=Decimal("60005.00"), timestamp=t0 + 10.0)
    is_crash, reason_crash = detector.update(
        price=Decimal("58500.00"),
        bid=Decimal("58495.00"),
        ask=Decimal("58505.00"),
        timestamp=t0 + 12.0,
    )
    assert is_crash
    assert "PRICE_FLASH_DISPLACEMENT" in reason_crash
    assert detector.is_halted(timestamp=t0 + 12.0)

    # In cooldown halt after 10s
    assert detector.is_halted(timestamp=t0 + 22.0)

    # After cooldown (30s) -> unhalted
    assert not detector.is_halted(timestamp=t0 + 45.0)
