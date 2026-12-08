"""
==============================================================================
TANGO QUANTITATIVE MICROSTRUCTURE & ORDER FLOW TOXICITY PHYSICS TESTS
Part of Checkpoint 4: Microstructure & Toxicity Physics Gate
==============================================================================
Verifies:
1. Real-time VPIN (Volume-Synchronized Probability of Informed Trading) & trade autocorrelation.
2. Queue-jump and pennying detection (switching to dynamic pegging or IOC taker).
3. Cross-asset lead-lag contagion filter (BTC 500ms momentum pausing altcoins).
4. Effective Spread vs Quoted Spread realization ratio (TCA structural slippage detection).
==============================================================================
"""

import pytest
from tango.core.fast_core import (
    FastVpinToxicityEngine,
    FastPennyDetector,
    FastCrossAssetContagionFilter,
    FastSpreadRealizationEngine,
)


class TestMicrostructureToxicityPhysics:
    """Verifies VPIN, queue jumping, cross-asset contagion, and spread realization."""

    def test_vpin_calculation_and_quote_widening(self):
        # 1. Balanced flow (zero toxicity): each 20-unit bucket contains 10 buy and 10 sell
        balanced_eng = FastVpinToxicityEngine(bucket_vol=20.0, toxicity_threshold=0.65)
        for i in range(20):
            # Ingest 10 buy and 10 sell into the same bucket
            balanced_eng.on_trade(price=65000.0, qty=10.0, side=1, timestamp_ns=1000 + i*200)
            balanced_eng.on_trade(price=65000.0, qty=10.0, side=-1, timestamp_ns=1000 + i*200 + 50)

        metrics_bal = balanced_eng.get_metrics()
        assert metrics_bal["vpin"] < 0.65
        assert not metrics_bal["is_toxic_flow"]
        assert metrics_bal["quote_widening_factor"] == 1.0

        # 2. Toxic one-sided sweep (pure buyer-initiated flow)
        toxic_eng = FastVpinToxicityEngine(bucket_vol=10.0, toxicity_threshold=0.65)
        for i in range(25):
            toxic_eng.on_trade(price=65000.0 + i, qty=10.0, side=1, timestamp_ns=2000 + i*100)

        metrics_tox = toxic_eng.get_metrics()
        assert metrics_tox["vpin"] >= 0.65
        assert metrics_tox["is_toxic_flow"] is True
        assert metrics_tox["quote_widening_factor"] >= 1.75

    def test_pennying_and_queue_jumping_detection(self):
        detector = FastPennyDetector(tick_size=0.10, micro_size_thresh=0.005)
        detector.set_active_quote(price=65000.00, side=1)

        now_ns = 1700000000000
        # 1-2 pennying events: no immediate response
        detector.on_depth_update(best_price=65000.10, best_qty=0.001, side=1, timestamp_ns=now_ns)
        res2 = detector.on_depth_update(best_price=65000.10, best_qty=0.001, side=1, timestamp_ns=now_ns + 10_000_000)
        assert res2["action"] == FastPennyDetector.ACTION_NONE
        assert not res2["is_pennying_active"]

        # 3rd pennying event: triggers ACTION_SWITCH_TO_DYNAMIC_PEG
        res3 = detector.on_depth_update(best_price=65000.10, best_qty=0.001, side=1, timestamp_ns=now_ns + 20_000_000)
        assert res3["action"] == FastPennyDetector.ACTION_SWITCH_TO_DYNAMIC_PEG
        assert res3["is_pennying_active"] is True

        # 5th pennying event: triggers aggressive ACTION_SWITCH_TO_IOC_TAKER
        detector.on_depth_update(best_price=65000.10, best_qty=0.001, side=1, timestamp_ns=now_ns + 30_000_000)
        res5 = detector.on_depth_update(best_price=65000.10, best_qty=0.001, side=1, timestamp_ns=now_ns + 40_000_000)
        assert res5["action"] == FastPennyDetector.ACTION_SWITCH_TO_IOC_TAKER

    def test_cross_asset_lead_lag_contagion(self):
        contagion = FastCrossAssetContagionFilter(max_move_pct=0.40)
        t0 = 1000000000000
        # Normal steady price
        contagion.on_lead_tick(price=65000.0, timestamp_ns=t0)
        res_calm = contagion.on_lead_tick(price=65020.0, timestamp_ns=t0 + 200_000_000)
        assert not res_calm["should_pause_altcoin"]

        # Sudden 0.6% crash in 500ms (65000 -> 64610)
        res_crash = contagion.on_lead_tick(price=64610.0, timestamp_ns=t0 + 550_000_000)
        assert res_crash["should_pause_altcoin"] is True
        assert res_crash["lead_momentum_pct"] >= 0.40

        # Normalization after volatility subsides: steady price at 64610 for > 500ms
        contagion.on_lead_tick(price=64610.0, timestamp_ns=t0 + 1_500_000_000)
        res_norm = contagion.on_lead_tick(price=64610.0, timestamp_ns=t0 + 2_100_000_000)
        assert not res_norm["should_pause_altcoin"]

    def test_spread_realization_and_adverse_selection(self):
        tca = FastSpreadRealizationEngine(threshold_ratio=1.25)

        # Baseline: fill at quoted touch
        # Bid: 65000.0, Ask: 65001.0, Mid: 65000.5, Fill: 65001.0 -> Effective Spread = 1.0, Ratio = 1.0
        rec_good = tca.record_fill(fill_price=65001.00, mid_at_send=65000.50, bid_at_send=65000.00, ask_at_send=65001.00, side=1)
        assert rec_good["realization_ratio"] == 1.0
        assert not rec_good["is_excessive_slippage"]

        # Severe slippage: filled at 65001.75
        # Effective Spread = 2 * (65001.75 - 65000.50) = 2.50 -> Ratio = 2.50 / 1.00 = 2.50 > 1.25
        for _ in range(5):
            rec_bad = tca.record_fill(fill_price=65001.75, mid_at_send=65000.50, bid_at_send=65000.00, ask_at_send=65001.00, side=1)
            assert rec_bad["is_excessive_slippage"] is True
            assert rec_bad["realization_ratio"] == 2.50

        stats = tca.get_stats()
        assert stats["has_structural_slippage"] is True
        assert stats["excessive_count"] == 5
        assert stats["rolling_ratio"] > 1.25
