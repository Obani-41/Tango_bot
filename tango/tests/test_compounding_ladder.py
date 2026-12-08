"""
Unit Tests for the Automated 10-Tier Equity-Unlock Compounding Ladder & Multi-Exchange Risk Engine.
Verifies:
1. 10-Tier progressive unlock schedule starting at $30 with 1000PEPEUSDT.
2. Minimum notional ($5.00 on Binance) & contract granularity filter.
3. Anti-Martingale Quarter-Kelly scaling with win-streak booster (up to 1.35x) and drawdown throttle.
4. Correlation bucketing (CRYPTO_MEME_BETA, USD_INVERSE, RISK_ON_EQUITIES).
5. Cross-exchange capital routing telemetry (Binance 100% -> Deriv sweep at $250).
6. 6% daily drawdown circuit breaker & 25% peak-to-trough kill switch.
"""

import pytest
import math
from tango.risk.compounding_risk_manager import (
    CompoundingLadderRiskManager,
    InstrumentSpec,
    OpenPosition,
    TradeApproval,
    ExecutionStage,
    build_compounding_ladder,
)


def test_initial_ladder_at_30_dollars():
    """Starts at $30 with 1000PEPEUSDT unlocked and all higher tiers gated."""
    rm = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)
    assert rm.equity == 30.0
    assert rm.peak_equity == 30.0
    assert rm.base_risk_pct == 0.015

    unlocked = rm.get_unlocked_symbols()
    assert "1000PEPEUSDT" in unlocked
    assert "SOLUSDT" not in unlocked
    assert "ETHUSDT" not in unlocked
    assert "BTCUSDT" not in unlocked
    assert "STEP_INDEX" not in unlocked
    assert "EURUSD" not in unlocked
    assert "XAUUSD" not in unlocked
    assert "MNQ" not in unlocked
    assert "SPY_OPT" not in unlocked


def test_step_by_step_compounding_unlocks():
    """Progressively verifies unlocking across all 10 tiers as capital compounds."""
    rm = build_compounding_ladder()

    # Tier 1 ($30): 1000PEPEUSDT
    assert "1000PEPEUSDT" in rm.get_unlocked_symbols()

    # Tier 2 ($50): Solana unlocks
    rm.update_equity(50.0)
    assert "SOLUSDT" in rm.get_unlocked_symbols()
    assert "ETHUSDT" not in rm.get_unlocked_symbols()

    # Tier 3 ($80): Ethereum unlocks
    rm.update_equity(80.0)
    assert "ETHUSDT" in rm.get_unlocked_symbols()
    assert "DOGEUSDT" not in rm.get_unlocked_symbols()

    # Tier 4 ($110): Dogecoin unlocks
    rm.update_equity(110.0)
    assert "DOGEUSDT" in rm.get_unlocked_symbols()

    # Tier 5 ($150 / $160): USDC & Bitcoin unlock
    rm.update_equity(150.0)
    assert "USDCUSDT" in rm.get_unlocked_symbols()
    assert "BTCUSDT" not in rm.get_unlocked_symbols()
    rm.update_equity(160.0)
    assert "BTCUSDT" in rm.get_unlocked_symbols()

    # Tier 6 ($250+): Deriv Synthetics unlock
    rm.update_equity(250.0)
    assert "STEP_INDEX" in rm.get_unlocked_symbols()
    rm.update_equity(275.0)
    assert "BOOM_1000" in rm.get_unlocked_symbols()
    rm.update_equity(320.0)
    assert "R_75" in rm.get_unlocked_symbols()

    # Tier 7 ($450): Forex Majors unlock
    rm.update_equity(450.0)
    assert "EURUSD" in rm.get_unlocked_symbols()
    assert "USDJPY" in rm.get_unlocked_symbols()

    # Tier 8 ($750): Precious Metals unlock
    rm.update_equity(750.0)
    assert "XAUUSD" in rm.get_unlocked_symbols()

    # Tier 9 ($1200): Micro Futures & Fractional Equities unlock
    rm.update_equity(1200.0)
    assert "MNQ" in rm.get_unlocked_symbols()
    assert "NVDA" in rm.get_unlocked_symbols()

    # Tier 10 ($2000): Options unlock
    rm.update_equity(2000.0)
    assert "SPY_OPT" in rm.get_unlocked_symbols()


def test_binance_min_notional_enforcement():
    """
    On Binance Futures, minimum order notional is $5.00 USDT.
    Verifies that stepped_qty is raised to satisfy $5.00 notional.
    """
    rm = build_compounding_ladder()

    # 1000PEPEUSDT at price 0.0125
    # If raw risk gave only 200 contracts (200 * 0.0125 = $2.50 notional),
    # the manager must raise quantity to at least 400 contracts (400 * 0.0125 = $5.00 notional)
    approval = rm.evaluate_trade(
        symbol="1000PEPEUSDT",
        direction=1,
        entry_price=0.0125,
        stop_loss=0.0122,  # 2.4% stop
    )
    assert approval.approved is True
    assert approval.notional_usd >= 5.0
    assert approval.qty % 100.0 == 0  # Respects qty_step


def test_anti_martingale_win_streak_booster():
    """
    Winning streaks scale risk up to 1.35x (+10% per consecutive win after 2 wins).
    """
    rm = build_compounding_ladder()
    base_risk = rm._anti_martingale_risk_pct(0.55, 2.0)

    # 2 wins: baseline
    rm.consecutive_wins = 2
    risk_2 = rm._anti_martingale_risk_pct(0.55, 2.0)
    assert risk_2 == pytest.approx(base_risk, 0.0001)

    # 3 wins: +10% boost (1.1x)
    rm.consecutive_wins = 3
    risk_3 = rm._anti_martingale_risk_pct(0.55, 2.0)
    assert risk_3 == pytest.approx(base_risk * 1.10, 0.0001)

    # 6 wins: capped at 1.35x
    rm.consecutive_wins = 6
    risk_6 = rm._anti_martingale_risk_pct(0.55, 2.0)
    assert risk_6 == pytest.approx(base_risk * 1.35, 0.0001)


def test_anti_martingale_losing_streak_decay():
    """
    Losing streaks cut risk by 20% per consecutive loss after 2 losses (0.80^n).
    """
    rm = build_compounding_ladder()
    base_risk = rm._anti_martingale_risk_pct(0.55, 2.0)

    # 3 consecutive losses: 0.8x
    rm.consecutive_losses = 3
    risk_3 = rm._anti_martingale_risk_pct(0.55, 2.0)
    assert risk_3 == pytest.approx(base_risk * 0.80, 0.0001)

    # 4 consecutive losses: 0.64x
    rm.consecutive_losses = 4
    risk_4 = rm._anti_martingale_risk_pct(0.55, 2.0)
    assert risk_4 == pytest.approx(base_risk * 0.64, 0.0001)


def test_correlation_bucketing_meme_coins():
    """
    1000PEPEUSDT and DOGEUSDT share CRYPTO_MEME_BETA.
    Combined risk cannot exceed max_bucket_heat (2.5% of equity).
    """
    rm = build_compounding_ladder()
    rm.update_equity(120.0)  # Unlocks Tier 4 DOGEUSDT

    # Max bucket risk at $120 is $120 * 2.5% = $3.00
    # Register 1000PEPEUSDT open position with $2.60 risk
    rm.open_positions["1000PEPEUSDT"] = OpenPosition(
        symbol="1000PEPEUSDT",
        exchange="binance",
        direction=1,
        qty=5000.0,
        notional_usd=62.5,
        entry_price=0.0125,
        stop_loss=0.01198,
        risk_dollars=2.60,
        correlation_bucket="CRYPTO_MEME_BETA",
    )

    # Second trade in DOGEUSDT (also Long in CRYPTO_MEME_BETA)
    # Remaining bucket risk = $3.00 - $2.60 = $0.40
    approval_doge = rm.evaluate_trade(
        symbol="DOGEUSDT",
        direction=1,
        entry_price=0.15,
        stop_loss=0.14,  # $0.01 stop
    )
    # At $5 min notional, min qty = 34 DOGE -> 34 * 0.01 = $0.34 risk -> fits in $0.40 remaining!
    # If stop was wider, it would be blocked
    approval_doge_wide = rm.evaluate_trade(
        symbol="DOGEUSDT",
        direction=1,
        entry_price=0.15,
        stop_loss=0.13,  # $0.02 stop -> 34 * 0.02 = $0.68 risk > $0.40 remaining!
    )
    assert approval_doge_wide.approved is False
    assert "Heat cap hit" in approval_doge_wide.reason or "safe cap" in approval_doge_wide.reason


def test_capital_routing_status_telemetry():
    """
    Verifies cross-exchange capital routing recommendations:
    - 100% on Binance until $250 equity
    - Deriv sweep telemetry at $250
    - Oanda sweep telemetry at $450
    """
    rm = build_compounding_ladder()

    # Under $250: 100% on Binance
    routing = rm.get_capital_routing_status()
    assert routing["binance_allocation_pct"] == 100.0
    assert "250.00" in routing["sweep_pending"]
    assert routing["capital_to_next_sweep"] == 220.0  # $250 - $30

    # Compounded to $300: 60% Binance, 40% Deriv
    rm.update_equity(300.0)
    routing_300 = rm.get_capital_routing_status()
    assert routing_300["binance_allocation_pct"] == 60.0
    assert routing_300["deriv_allocation_pct"] == 40.0
    assert "450.00" in routing_300["sweep_pending"]


def test_circuit_breakers():
    """Daily 6% loss pauses trading; 25% peak-to-trough halts execution."""
    rm = build_compounding_ladder()

    # Daily drawdown check
    rm.update_equity(28.0)  # Loss of $2.00 on $30 = 6.67% > 6.0%
    assert rm.halted is True
    assert "DAILY HALT" in rm.halt_reason

    # Reset on new UTC day
    rm.update_equity(28.0, new_utc_day=True)
    assert rm.halted is False

    # Hard kill check: peak $40 dropped to $29 (27.5% > 25%)
    rm.peak_equity = 40.0
    rm.update_equity(29.0)
    assert rm.halted is True
    assert "HARD KILL" in rm.halt_reason
