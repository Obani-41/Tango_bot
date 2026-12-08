"""
Tests for Tango Native Package 30: Multi-Venue Clearing, Settlement & Collateral Atomicity.
Validates:
1. Cross-Venue Hedge Leg Atomicity & Emergency Scratch (< 5 ms SLA).
2. Dynamic Liquidation Price (P_liq) & Safety Floor Buffer (distance > 15%, margin_ratio < 40%).
3. Real-Time Funding Rate & Spot Margin Borrow Interest Accrual.
4. Exchange Balance & Wallet Transfer Guard (preventing false drawdown circuit breaker trips).
"""

import subprocess
import os
import pytest
from tango.core.fast_core import (
    fast_evaluate_legging_risk,
    fast_evaluate_liquidation_buffer,
    FundingAndBorrowCarryTracker,
    WalletTransferBalanceGuard
)


def test_cross_venue_legging_guard_emergency_scratch():
    """Verify emergency scratch executes within < 5 ms SLA upon Leg B failure."""
    t0 = 1_000_000_000
    t1 = 1_000_450_000  # 450 us (0.45 ms) later

    # Case 1: Leg A filled, Leg B rejected -> Trigger immediate scratch
    res = fast_evaluate_legging_risk(
        intent_id=101, strategy_id=1, leg_a_side=1, target_qty=1.0,
        leg_a_filled_qty=1.0, leg_a_fill_price=95000.0, leg_a_fill_ts_ns=t0,
        leg_b_rejected=True, leg_b_filled_qty=0.0,
        scratch_market_price=94990.0, now_ns=t1
    )
    assert res["scratch_triggered"] is True
    assert res["scratched_qty"] == 1.0
    assert res["scratch_price"] == 94990.0
    assert res["scratch_latency_ms"] <= 5.0
    assert res["meets_sla"] is True

    # Case 2: Symmetrical fills -> Zero legging risk
    res_ok = fast_evaluate_legging_risk(
        intent_id=102, strategy_id=1, leg_a_side=1, target_qty=1.0,
        leg_a_filled_qty=1.0, leg_a_fill_price=95000.0, leg_a_fill_ts_ns=t0,
        leg_b_rejected=False, leg_b_filled_qty=1.0,
        scratch_market_price=95000.0, now_ns=t1
    )
    assert res_ok["scratch_triggered"] is False
    assert res_ok["scratched_qty"] == 0.0


def test_dynamic_liquidation_buffer_and_derisking():
    """Verify liquidation price calculation and pre-emptive reduce-only IOC de-risking."""
    # Long 2 BTC @ $95k with $10k wallet balance and 5% MMR
    # Mark price drops to $91k -> Distance to liquidation breaches 15% floor
    assess = fast_evaluate_liquidation_buffer(
        position_side=1,
        entry_price=95000.0,
        position_qty=2.0,
        mark_price=91000.0,
        wallet_balance=10000.0,
        mmr=0.05
    )
    assert assess["estimated_liq_price"] > 90000.0
    assert assess["distance_to_liq_pct"] < 0.15  # Breached!
    assert assess["safety_floor_breached"] is True
    assert assess["required_derisk_qty"] > 0.0
    assert assess["reduce_only_action"] == -1  # SELL to de-risk long position

    # Safe position: Long 0.1 BTC @ $95k with $10k wallet balance
    assess_safe = fast_evaluate_liquidation_buffer(
        position_side=1,
        entry_price=95000.0,
        position_qty=0.1,
        mark_price=95000.0,
        wallet_balance=10000.0,
        mmr=0.05
    )
    assert assess_safe["safety_floor_breached"] is False
    assert assess_safe["distance_to_liq_pct"] > 0.50


def test_funding_and_borrow_carry_deductions():
    """Verify perpetual funding and spot margin borrow interest are accrued into net economic PnL."""
    tracker = FundingAndBorrowCarryTracker()

    # Accrue perpetual funding: Long 2 BTC @ $95k, funding rate +0.01%
    tracker.accrue_funding(position_qty=2.0, mark_price=95000.0, funding_rate=0.0001)  # $19.00
    # Accrue spot margin borrow: Borrowed $50k @ 0.002%/hr for 5 hours
    tracker.accrue_borrow(borrowed_usd=50000.0, hourly_rate_pct=0.002, elapsed_hours=5.0)  # $5.00
    # Record fees: $7.60
    tracker.record_fees(7.60)

    # Compute net economic PnL given gross trading PnL of $50.00
    pnl = tracker.compute_net_pnl(gross_pnl=50.0)
    assert pnl["gross_trading_pnl"] == 50.0
    assert pnl["cumulative_funding_paid"] == 19.0
    assert pnl["cumulative_borrow_interest"] == 5.0
    assert pnl["cumulative_fees"] == 7.60
    assert abs(pnl["total_carry_costs"] - 31.60) < 1e-4
    assert abs(pnl["net_economic_pnl"] - 18.40) < 1e-4


def test_wallet_transfer_guard_drawdown_invariants():
    """Verify external capital deposits and withdrawals do not falsify trading drawdown metrics."""
    guard = WalletTransferBalanceGuard(initial_capital=100000.0)

    # 1. Trading profit of $3,000
    guard.record_trading_pnl(realized_delta=3000.0)
    a1 = guard.evaluate_audit()
    assert a1["current_wallet_balance"] == 103000.0
    assert a1["adjusted_peak_equity"] == 103000.0
    assert a1["true_trading_drawdown_pct"] == 0.0

    # 2. Treasury withdrawal of $40,000
    guard.process_transfer(amount=40000.0, is_deposit=False)
    a2 = guard.evaluate_audit()
    assert a2["current_wallet_balance"] == 63000.0
    assert a2["adjusted_peak_equity"] == 63000.0
    # INVARIANT: Capital withdrawal must NOT be treated as a trading loss or trip circuit breakers!
    assert a2["true_trading_drawdown_pct"] == 0.0

    # 3. Genuine trading loss of $1,260 on remaining equity
    guard.record_trading_pnl(realized_delta=-1260.0)
    a3 = guard.evaluate_audit()
    assert a3["current_wallet_balance"] == 61740.0
    # Drawdown: 1260 / 63000 = 0.02 (2.0%)
    assert abs(a3["true_trading_drawdown_pct"] - 0.02) < 1e-4
    assert a3["drawdown_pct_display"] == "2.00%"


def test_native_clearing_collateral_binary():
    """Execute native C++ clearing and collateral verification binary."""
    bin_path = "/home/user/tango/cpp/test_multivenue_clearing_collateral"
    assert os.path.exists(bin_path), "Native test binary must be compiled"
    proc = subprocess.run([bin_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.returncode == 0, f"Native test failed: {proc.stderr}"
    assert "ALL MULTI-VENUE CLEARING & COLLATERAL ATOMICITY TESTS PASSED" in proc.stdout
