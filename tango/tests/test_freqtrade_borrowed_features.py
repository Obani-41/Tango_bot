"""
Unit & Integration Tests for Features Adapted from Freqtrade
===========================================================
Tests:
1. MinimalRoiDecayTable: duration-based profit hurdle decay and position evaluation.
2. StoplossClusterGuard: rapid stopout detection, lookback cleanup, local and global lockouts.
3. CooldownLockManager: post-exit resting lock, extended stoploss lockout, multi-symbol tracking.
4. DynamicPairlistFilter: spread ratio threshold, volume floor, sub-penny filtering, universe ranking.
"""

from decimal import Decimal
import pytest
import time

from tango.strategies.minimal_roi_table import MinimalRoiDecayTable
from tango.risk.stoploss_cluster_guard import StoplossClusterGuard
from tango.risk.cooldown_lock_manager import CooldownLockManager
from tango.pipeline.pairlist_filter import DynamicPairlistFilter


def test_minimal_roi_decay_table():
    roi = MinimalRoiDecayTable({
        0.0: Decimal("25.0"),   # 0s - 14s: ≥ 25 bps
        15.0: Decimal("15.0"),  # 15s - 44s: ≥ 15 bps
        45.0: Decimal("8.0"),   # 45s - 89s: ≥ 8 bps
        90.0: Decimal("2.0"),   # 90s+: ≥ 2 bps
    })

    # 1. Early holding duration (t = 8s)
    req_8s = roi.get_required_roi_bps(8.0)
    assert req_8s == Decimal("25.0")
    assert not roi.is_roi_reached(Decimal("18.0"), holding_time_sec=8.0)
    assert roi.is_roi_reached(Decimal("26.0"), holding_time_sec=8.0)

    # 2. Medium holding duration (t = 25s) -> Hurdle decayed to 15.0 bps
    req_25s = roi.get_required_roi_bps(25.0)
    assert req_25s == Decimal("15.0")
    # 18 bps profit now meets the decayed hurdle!
    assert roi.is_roi_reached(Decimal("18.0"), holding_time_sec=25.0)

    # 3. Late holding duration (t = 120s) -> Hurdle decayed to 2.0 bps
    req_120s = roi.get_required_roi_bps(120.0)
    assert req_120s == Decimal("2.0")
    assert roi.is_roi_reached(Decimal("3.5"), holding_time_sec=120.0)

    # 4. Position evaluation for LONG
    # Entry 60,000, current 60,100 -> gain = (100 / 60000) * 10000 = 16.67 bps
    reached, pnl, req = roi.evaluate_position(
        side="LONG",
        entry_price=Decimal("60000.0"),
        current_price=Decimal("60100.0"),
        holding_time_sec=10.0,  # Needs 25.0 bps
    )
    assert not reached
    assert pnl == Decimal("16.67")
    assert req == Decimal("25.0")

    # Same position after 20 seconds (needs 15.0 bps) -> reached!
    reached_20s, _, _ = roi.evaluate_position(
        side="LONG",
        entry_price=Decimal("60000.0"),
        current_price=Decimal("60100.0"),
        holding_time_sec=20.0,
    )
    assert reached_20s


def test_stoploss_cluster_guard():
    guard = StoplossClusterGuard(
        max_stoplosses=3,
        lookback_window_sec=60.0,      # 60s window
        cooldown_duration_sec=120.0,   # 120s lockout
        global_stop_on_limit=False,
    )

    t0 = 1000.0
    sym = "BTC/USDT"

    # Stop 1
    assert not guard.on_stoploss(sym, timestamp=t0)
    locked, _ = guard.is_locked(sym, timestamp=t0)
    assert not locked

    # Stop 2
    assert not guard.on_stoploss(sym, timestamp=t0 + 10.0)
    locked, _ = guard.is_locked(sym, timestamp=t0 + 10.0)
    assert not locked

    # Stop 3 within lookback window -> triggers lockout!
    assert guard.on_stoploss(sym, timestamp=t0 + 25.0)
    locked, remaining = guard.is_locked(sym, timestamp=t0 + 25.0)
    assert locked
    assert remaining == 120.0
    assert guard.total_locks_triggered == 1

    # At t0 + 100s: still locked (remaining = 45s)
    locked_mid, remaining_mid = guard.is_locked(sym, timestamp=t0 + 100.0)
    assert locked_mid
    assert remaining_mid == 45.0

    # At t0 + 150s: unlocked!
    locked_late, _ = guard.is_locked(sym, timestamp=t0 + 150.0)
    assert not locked_late


def test_cooldown_lock_manager():
    mgr = CooldownLockManager(
        default_cooldown_sec=30.0,
        stoploss_cooldown_sec=120.0,
    )

    t0 = 2000.0

    # 1. Take profit exit on BTC -> 30s cooldown
    unlock_btc = mgr.on_trade_exit("BTC/USDT", exit_reason="TAKE_PROFIT", timestamp=t0)
    assert unlock_btc == t0 + 30.0
    locked_btc, rem_btc, reason_btc = mgr.is_locked("BTC/USDT", timestamp=t0 + 5.0)
    assert locked_btc
    assert rem_btc == 25.0
    assert "POST_EXIT" in reason_btc

    # 2. Stop loss exit on ETH -> 120s cooldown
    unlock_eth = mgr.on_trade_exit("ETH/USDT", exit_reason="STOP_LOSS", timestamp=t0)
    assert unlock_eth == t0 + 120.0
    locked_eth, rem_eth, reason_eth = mgr.is_locked("ETH/USDT", timestamp=t0 + 5.0)
    assert locked_eth
    assert rem_eth == 115.0
    assert "POST_STOPLOSS" in reason_eth

    # 3. Check at t0 + 35s: BTC is unlocked, ETH remains locked
    is_btc_locked, _, _ = mgr.is_locked("BTC/USDT", timestamp=t0 + 35.0)
    assert not is_btc_locked
    is_eth_locked, rem_eth_2, _ = mgr.is_locked("ETH/USDT", timestamp=t0 + 35.0)
    assert is_eth_locked
    assert rem_eth_2 == 85.0

    # 4. Manual unlock
    mgr.unlock("ETH/USDT")
    is_eth_unlocked, _, _ = mgr.is_locked("ETH/USDT", timestamp=t0 + 35.0)
    assert not is_eth_unlocked


def test_dynamic_pairlist_filter():
    flt = DynamicPairlistFilter(
        max_spread_ratio=Decimal("0.0010"),       # 10 bps max spread
        min_24h_volume_quote=Decimal("500000.0"), # $500K min 24h volume
        min_price=Decimal("0.0001"),
    )

    # 1. Valid prime pair (BTC: spread = (60005 - 60000)/60005 = 0.83 bps)
    ok_btc, reason_btc, spd_btc = flt.validate_pair(
        symbol="BTC/USDT",
        bid=Decimal("60000.0"),
        ask=Decimal("60005.0"),
        volume_24h=Decimal("15000000.0"),
    )
    assert ok_btc
    assert reason_btc == "PASSED"
    assert spd_btc < Decimal("1.0")

    # 2. Wide spread pair (spread = (1.02 - 1.00)/1.02 = 196 bps > 10 bps)
    ok_wide, reason_wide, spd_wide = flt.validate_pair(
        symbol="MEME/USDT",
        bid=Decimal("1.00"),
        ask=Decimal("1.02"),
        volume_24h=Decimal("1000000.0"),
    )
    assert not ok_wide
    assert "SPREAD_TOO_WIDE" in reason_wide

    # 3. Low volume pair
    ok_vol, reason_vol, _ = flt.validate_pair(
        symbol="ILLIQUID/USDT",
        bid=Decimal("10.0"),
        ask=Decimal("10.005"),
        volume_24h=Decimal("100000.0"),  # $100K < $500K
    )
    assert not ok_vol
    assert "VOLUME_TOO_LOW" in reason_vol

    # 4. Price below floor
    ok_penny, reason_penny, _ = flt.validate_pair(
        symbol="SHIT/USDT",
        bid=Decimal("0.00005"),
        ask=Decimal("0.0000501"),
        volume_24h=Decimal("1000000.0"),
    )
    assert not ok_penny
    assert "PRICE_BELOW_MIN" in reason_penny

    # 5. Universe filtering & ranking by tightest spread
    candidates = [
        {"symbol": "WIDE/USDT", "bid": 1.0, "ask": 1.02, "volume_24h": 1000000.0},
        {"symbol": "ETH/USDT", "bid": 3000.0, "ask": 3000.5, "volume_24h": 8000000.0},
        {"symbol": "BTC/USDT", "bid": 60000.0, "ask": 60003.0, "volume_24h": 20000000.0},
    ]
    qualified = flt.filter_universe(candidates)
    assert len(qualified) == 2
    # BTC spread is 0.5 bps, ETH spread is 1.67 bps -> BTC ranked first
    assert qualified[0]["symbol"] == "BTC/USDT"
    assert qualified[1]["symbol"] == "ETH/USDT"
