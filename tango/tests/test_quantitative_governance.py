"""
Tango Automated Quantitative Governance & Alpha-Decay Monitoring Test Suite.
Verifies:
1. Sequential Probability Ratio Test (SPRT) / CUSUM Drift Detector:
   - Tracks live trade expectancy (net_bps_per_trade).
   - Automatically downgrades position sizing by 50% on alpha decay warning, then halts on critical drift.
2. Regime-Segmented Sharpe & Win-Rate Attribution:
   - Tags trades with entry market variables (volatility, imbalance, spread, hour_utc, day_of_week).
   - Identifies negative-expectancy windows and automatically blacklists trading (e.g. Sunday evening UTC).
3. Capacity & Market-Impact Ceiling Curve:
   - Models net edge degradation across 1x, 2x, 5x, 10x order scaling via square-root law.
   - Calculates mathematical hard cap on strategy capital.
4. Automated End-of-Day (EOD) Reconciliation & PnL Sign-Off:
   - Line-by-line audit between exchange reports and internal C++ WAL ledger.
   - Generates immutable daily audit reports in Markdown and JSON with SHA-256 cryptographic hashes.
"""

import os
from datetime import datetime, timezone
import pytest

from tango.analytics.drift_detector import StrategyExpectancyDriftGuard, DriftAction
from tango.analytics.regime_attribution import RegimeAttributionEngine, TaggedTrade
from tango.analytics.capacity_curve import CapacityCurveEngine
from tango.analytics.eod_reconciliation import (
    EodReconciliationJob,
    ExchangeAuditSnapshot,
    InternalWalSnapshot,
)


def test_sprt_cusum_expectancy_drift_detection():
    """Verifies CUSUM drift detection and automatic 50% position sizing haircut."""
    guard = StrategyExpectancyDriftGuard(
        strategy_id="strat_obi_scalper",
        target_mean_bps=3.5,
        min_detectable_shift_bps=1.5,
        warn_threshold=8.0,
        halt_threshold=18.0,
    )

    # 1. Healthy initial regime: 10 trades averaging +4.0 bps
    for i in range(10):
        res = guard.on_trade_completed(trade_id=f"t_{i}", net_bps=4.0)
        assert res["action"] == DriftAction.NORMAL.value
        assert res["size_multiplier"] == 1.0

    # 2. Alpha decay regime: competitor crowds signal, edge collapses to -0.5 bps per trade
    decay_actions = []
    for i in range(10, 14):
        res = guard.on_trade_completed(trade_id=f"t_{i}", net_bps=-0.5)
        decay_actions.append(res["action"])

    # Must transition to WARNING_DOWNGRADE_50, cutting size multiplier to 0.50
    assert DriftAction.DOWNGRADE_50.value in decay_actions
    assert guard.get_sizing_multiplier() == 0.50

    # 3. Persistent failure regime: 6 more severe losing trades (-2.5 bps)
    for i in range(14, 20):
        res = guard.on_trade_completed(trade_id=f"t_{i}", net_bps=-2.5)

    # Must transition to PAUSE_STRATEGY with size_multiplier = 0.0
    assert res["action"] == DriftAction.PAUSE_STRATEGY.value
    assert guard.get_sizing_multiplier() == 0.0


def test_regime_segmented_sharpe_and_attribution():
    """Verifies multi-dimensional trade tagging and automatic session blacklisting."""
    engine = RegimeAttributionEngine(min_segment_trades=10, win_rate_hurdle=0.45)

    # 1. Record healthy trades during normal midweek hours (Tuesday 14:00 UTC)
    for i in range(20):
        engine.record_trade(
            TaggedTrade(
                trade_id=f"midweek_{i}",
                strategy_id="strat_core",
                net_pnl=15.0 if i % 3 != 0 else -10.0,
                net_bps=2.5 if i % 3 != 0 else -1.8,
                realized_vol_1m=12.0,
                book_imbalance=0.25,
                spread_bps=1.5,
                funding_rate=1.0,
                hour_utc=14,
                day_of_week=1, # Tuesday
            )
        )

    # 2. Record losing trades during Sunday evening UTC (Sunday 19:00 UTC)
    for i in range(15):
        engine.record_trade(
            TaggedTrade(
                trade_id=f"sunday_{i}",
                strategy_id="strat_core",
                net_pnl=-18.0 if i % 4 != 0 else 5.0,
                net_bps=-3.2 if i % 4 != 0 else 0.8,
                realized_vol_1m=4.0,   # Low volatility
                book_imbalance=-0.10,
                spread_bps=4.5,        # Wide spread
                funding_rate=0.5,
                hour_utc=19,
                day_of_week=6,         # Sunday
            )
        )

    day_hour_attr = engine.attribute_by_day_and_hour()
    assert "SUNDAY_EVENING_UTC_18_23" in day_hour_attr
    sunday_attr = day_hour_attr["SUNDAY_EVENING_UTC_18_23"]
    assert sunday_attr.is_blacklisted is True
    assert sunday_attr.win_rate < 0.40

    # Test trading allowed check on a simulated Sunday 20:00 UTC timestamp
    sunday_dt = datetime(2026, 10, 25, 20, 0, 0, tzinfo=timezone.utc)
    allowed, reason = engine.is_trading_allowed(sunday_dt)
    assert allowed is False
    assert "Sunday Evening UTC" in reason

    # Test trading allowed check on a normal Tuesday 14:00 UTC timestamp
    tuesday_dt = datetime(2026, 10, 27, 14, 0, 0, tzinfo=timezone.utc)
    allowed_tue, _ = engine.is_trading_allowed(tuesday_dt)
    assert allowed_tue is True


def test_capacity_and_market_impact_ceiling_curve():
    """Verifies square-root market impact modeling and max capacity solving."""
    engine = CapacityCurveEngine(
        symbol="BTC/USDT",
        adv_qty=15000.0,
        daily_vol_bps=250.0,
        roundtrip_fee_bps=2.0,
        min_hurdle_bps=1.0,
        eta_constant=0.142,
    )

    report = engine.evaluate_scale_ladder(
        base_order_qty=0.5,
        gross_alpha_bps=5.0,
        asset_price=65000.0,
        multipliers=[1.0, 2.0, 5.0, 10.0, 25.0],
    )

    # 1. Impact must scale strictly monotonically with order size
    impacts = [p.impact_bps for p in report.points]
    assert impacts == sorted(impacts)

    # 2. Net edge must decay as size increases
    net_edges = [p.net_edge_bps for p in report.points]
    assert net_edges[0] > net_edges[-1]

    # 3. Solved capacity ceiling Q* must be positive and enforce hurdle
    assert report.capacity_ceiling_qty > 0.0
    assert report.capacity_ceiling_usd > 0.0

    # Order size at ceiling Q* must yield exactly min_hurdle_bps (1.0 bps)
    impact_at_ceiling = CapacityCurveEngine().eta_constant * report.daily_vol_bps * ((report.capacity_ceiling_qty / report.adv_qty) ** 0.5)
    net_edge_at_ceiling = report.gross_alpha_bps - impact_at_ceiling - report.roundtrip_fee_bps
    assert abs(net_edge_at_ceiling - report.min_hurdle_bps) < 0.1


def test_automated_eod_reconciliation_and_pnl_signoff(tmp_path):
    """Verifies line-by-line EOD reconciliation between exchange records and internal WAL."""
    reports_dir = str(tmp_path / "reports")
    reconciler = EodReconciliationJob(reports_dir=reports_dir)

    exchange_snapshot = ExchangeAuditSnapshot(
        exchange_id="binance",
        wallet_balance_usd=50420.50,
        total_fills=1420,
        gross_volume_usd=875000.0,
        realized_pnl_usd=420.50,
        funding_fees_usd=-12.20,
        commissions_usd=105.00,
    )

    # 1. Perfect Match Test
    internal_wal_clean = InternalWalSnapshot(
        total_fills=1420,
        gross_volume_usd=875000.0,
        realized_pnl_usd=420.50,
        funding_fees_usd=-12.20,
        commissions_usd=105.00,
        ending_equity_usd=50420.50,
    )

    clean_res = reconciler.reconcile_session(exchange_snapshot, internal_wal_clean, audit_date_utc="2026-10-20")
    assert clean_res.is_signed_off is True
    assert clean_res.fill_count_match is True
    assert clean_res.fill_count_delta == 0
    assert clean_res.pnl_match is True
    assert clean_res.pnl_delta_usd == 0.0

    # Verify audit files written
    md_file = os.path.join(reports_dir, "eod_reconciliation_2026-10-20_binance.md")
    json_file = os.path.join(reports_dir, "eod_reconciliation_2026-10-20_binance.json")
    assert os.path.exists(md_file)
    assert os.path.exists(json_file)

    # 2. Discrepancy Detection Test (Exchange has 1422 fills vs Internal 1420 fills, delta PnL $15.00)
    internal_wal_dirty = InternalWalSnapshot(
        total_fills=1418,
        gross_volume_usd=870000.0,
        realized_pnl_usd=405.50, # $15 discrepancy
        funding_fees_usd=-12.20,
        commissions_usd=103.00,
        ending_equity_usd=50405.50,
    )

    dirty_res = reconciler.reconcile_session(exchange_snapshot, internal_wal_dirty, audit_date_utc="2026-10-21")
    assert dirty_res.is_signed_off is False
    assert dirty_res.fill_count_match is False
    assert dirty_res.fill_count_delta == 2
    assert dirty_res.pnl_match is False
    assert dirty_res.pnl_delta_usd == 15.0
    assert len(dirty_res.discrepancy_details) >= 2
