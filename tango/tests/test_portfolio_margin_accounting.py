"""
Unit & Integration Tests for Multi-Symbol Portfolio, Margin & PnL Accounting Engine (Package 39).
Verifies:
1. Cross-Symbol Exposure & Correlation Cap across 8 simultaneous symbols (BTC, ETH, SOL, AVAX, etc.).
2. Unrealized PnL Mark-Price vs. Last-Price Divergence and False Panic Liquidation Suppression.
3. Partial-Fill Fee & Average Entry Price (VWAP) Calculus with 1e-12 precision across 5 fills.
4. Zero-Position State Reset (Flat Cleanliness) eliminating residual 1e-16 floating-point dust.
"""

import pytest
import math
from tango.core.fast_core import (
    FastPortfolioRiskGate,
    fast_perpetual_mark_risk_evaluate,
    FastPositionVwapLedger,
)


class TestMultiSymbolExposureAndCorrelationCap:
    """Verifies portfolio-wide gross notional and correlation bucket leverage caps."""

    def test_8_symbol_simultaneous_exposure_and_bucket_rejection(self):
        # Account equity: $1,000. Max leverage: 2.0x -> Max gross notional: $2,000.00
        gate = FastPortfolioRiskGate(account_equity=1000.0, max_portfolio_leverage=2.0)

        # Bucket 1 (CRYPTO_L1_BETA): max 1.0x leverage ($1,000.00 cap)
        # Bucket 2 (CRYPTO_MEME_BETA): max 0.5x leverage ($500.00 cap)
        # Bucket 3 (CRYPTO_DEFI): max 0.5x leverage ($500.00 cap)
        gate.set_bucket_cap(bucket_id=1, max_bucket_leverage=1.0)
        gate.set_bucket_cap(bucket_id=2, max_bucket_leverage=0.5)
        gate.set_bucket_cap(bucket_id=3, max_bucket_leverage=0.5)

        # Register 8 active symbols:
        # L1: BTC, ETH, SOL, AVAX
        gate.register_symbol("BTCUSDT", bucket_id=1, position_qty=0.005, mark_price=60000.0)  # $300
        gate.register_symbol("ETHUSDT", bucket_id=1, position_qty=0.100, mark_price=3000.0)   # $300
        gate.register_symbol("SOLUSDT", bucket_id=1, position_qty=1.500, mark_price=150.0)    # $225
        gate.register_symbol("AVAXUSDT", bucket_id=1, position_qty=0.0, mark_price=25.0)      # $0
        # Current L1 notional = 300 + 300 + 225 = $825.00 (Cap = $1,000.00)

        # Meme: DOGE, 1000PEPE
        gate.register_symbol("DOGEUSDT", bucket_id=2, position_qty=0.0, mark_price=0.15)
        gate.register_symbol("1000PEPEUSDT", bucket_id=2, position_qty=0.0, mark_price=0.010)

        # DeFi: UNI, LINK
        gate.register_symbol("UNIUSDT", bucket_id=3, position_qty=0.0, mark_price=10.0)
        gate.register_symbol("LINKUSDT", bucket_id=3, position_qty=0.0, mark_price=15.0)

        # 1. AVAX order for 10.0 units @ $25 = $250.00 notional
        # Proposed L1 notional = 825 + 250 = $1,075.00 > $1,000.00 cap!
        res_reject = gate.evaluate_order("AVAXUSDT", side=1, order_qty=10.0, order_price=25.0)
        assert res_reject["is_approved"] is False
        assert res_reject["reject_code"] == 2  # REJECT_CORRELATION_BUCKET_CAP_EXCEEDED
        assert math.isclose(res_reject["proposed_bucket_gross_notional"], 1075.0, abs_tol=1e-3)
        # Remaining bucket capacity: 1000 - 825 = 175, so allowed qty = 175 / 25 = 7.0
        assert math.isclose(res_reject["max_allowed_order_qty"], 7.0, abs_tol=1e-3)

        # 2. Conforming AVAX order for 6.0 units @ $25 = $150.00 notional
        # Proposed L1 notional = 825 + 150 = $975.00 <= $1,000.00 cap
        res_approve = gate.evaluate_order("AVAXUSDT", side=1, order_qty=6.0, order_price=25.0)
        assert res_approve["is_approved"] is True
        assert res_approve["reject_code"] == 0
        assert math.isclose(res_approve["proposed_bucket_gross_notional"], 975.0, abs_tol=1e-3)

        # 3. Test Portfolio-Wide Total Gross Notional Ceiling ($2,000.00)
        # Update AVAX to 6.0 units ($150) -> total L1 = $975
        gate.register_symbol("AVAXUSDT", bucket_id=1, position_qty=6.0, mark_price=25.0)
        # Add Meme: DOGE ($300), PEPE ($100) -> total Meme = $400 (Cap = $500)
        gate.register_symbol("DOGEUSDT", bucket_id=2, position_qty=2000.0, mark_price=0.15)
        gate.register_symbol("1000PEPEUSDT", bucket_id=2, position_qty=10000.0, mark_price=0.010)
        # Add DeFi: UNI ($400) -> total DeFi = $400 (Cap = $500)
        gate.register_symbol("UNIUSDT", bucket_id=3, position_qty=40.0, mark_price=10.0)
        # Current portfolio total gross notional = 975 + 400 + 400 = $1,775.00

        # Try placing LINK order for 20.0 units @ $15 = $300 notional
        # Proposed total = 1775 + 300 = $2,075.00 > $2,000.00 ceiling!
        res_port_reject = gate.evaluate_order("LINKUSDT", side=1, order_qty=20.0, order_price=15.0)
        assert res_port_reject["is_approved"] is False
        assert res_port_reject["reject_code"] in (1, 2)


class TestMarkPriceVsLastPriceDivergence:
    """Verifies that perpetual liquidation checks use Mark Price and suppress flash wicks on LTP."""

    def test_outlier_wick_panic_liquidation_suppression(self):
        # Long BTC position
        side = 1
        entry_price = 60000.0
        qty = 1.0
        wallet_balance = 10000.0
        mmr = 0.005  # 0.5%
        threshold_bps = 300.0

        # Expected P_liq = (60000 * 1.0 - 10000) / (1.0 * (1 - 0.005)) = 50000 / 0.995 = 50251.256
        res_normal = fast_perpetual_mark_risk_evaluate(
            position_side=side,
            entry_price=entry_price,
            position_qty=qty,
            mark_price=62000.0,
            last_price=61980.0,
            wallet_balance=wallet_balance,
            mmr=mmr,
            max_divergence_threshold_bps=threshold_bps,
        )
        assert res_normal["action"] == 0  # ACTION_SAFE
        assert math.isclose(res_normal["p_liq"], 50000.0 / 0.995, rel_tol=1e-4)
        assert res_normal["panic_liquidation_suppressed"] is False
        assert res_normal["is_outlier_wick_detected"] is False

        # Flash crash wick: LTP collapses to $48,000 (< P_liq $50,251), while Mark Price is $61,500
        res_wick = fast_perpetual_mark_risk_evaluate(
            position_side=side,
            entry_price=entry_price,
            position_qty=qty,
            mark_price=61500.0,
            last_price=48000.0,
            wallet_balance=wallet_balance,
            mmr=mmr,
            max_divergence_threshold_bps=threshold_bps,
        )
        assert res_wick["is_outlier_wick_detected"] is True
        assert res_wick["panic_liquidation_suppressed"] is True  # CRITICAL: Suppressed!
        assert res_wick["action"] == 1  # ACTION_WARNING_DIVERGENCE, NOT liquidation breach!
        assert res_wick["distance_to_liq_mark_pct"] > 0.15  # Mark distance is 18.29% safe

    def test_legitimate_mark_price_liquidation_breach(self):
        # Mark Price actually collapses below P_liq ($50,000 <= $50,251)
        res_breach = fast_perpetual_mark_risk_evaluate(
            position_side=1,
            entry_price=60000.0,
            position_qty=1.0,
            mark_price=50000.0,
            last_price=50000.0,
            wallet_balance=10000.0,
            mmr=0.005,
            max_divergence_threshold_bps=300.0,
        )
        assert res_breach["action"] == 3  # ACTION_PANIC_LIQUIDATION_BREACH


class TestPartialFillVwapAndFeeCalculus:
    """Verifies incremental VWAP entry price and realized PnL across 5 partial fills to 1e-12."""

    def test_5_partial_fills_vwap_and_realized_pnl(self):
        ledger = FastPositionVwapLedger(lot_size=1e-8)
        t0 = 1700000000000000000

        # Fill 1: Buy 0.20 BTC @ $60,000.0, Maker (-0.0001 rebate)
        ok1 = ledger.record_fill(fill_side=1, fill_qty=0.20, fill_price=60000.0, fee_rate=-0.0001, is_maker=True, timestamp_ns=t0)
        assert ok1 is True
        s1 = ledger.get_state()
        assert math.isclose(s1["net_qty"], 0.20, abs_tol=1e-12)
        assert math.isclose(s1["avg_entry_price"], 60000.0, abs_tol=1e-12)

        # Fill 2: Buy 0.30 BTC @ $60,200.0, Taker (+0.0004 fee)
        # Expected avg: (0.2*60000 + 0.3*60200) / 0.5 = 30060 / 0.5 = 60120.0
        ok2 = ledger.record_fill(fill_side=1, fill_qty=0.30, fill_price=60200.0, fee_rate=0.0004, is_maker=False, timestamp_ns=t0 + 1000)
        assert ok2 is True
        s2 = ledger.get_state()
        assert math.isclose(s2["net_qty"], 0.50, abs_tol=1e-12)
        assert math.isclose(s2["avg_entry_price"], 60120.0, abs_tol=1e-12)

        # Fill 3: Buy 0.50 BTC @ $60,500.0, Maker (-0.0001 rebate)
        # Expected avg: (0.5*60120 + 0.5*60500) / 1.0 = 60310.0
        ok3 = ledger.record_fill(fill_side=1, fill_qty=0.50, fill_price=60500.0, fee_rate=-0.0001, is_maker=True, timestamp_ns=t0 + 2000)
        assert ok3 is True
        s3 = ledger.get_state()
        assert math.isclose(s3["net_qty"], 1.00, abs_tol=1e-12)
        assert math.isclose(s3["avg_entry_price"], 60310.0, abs_tol=1e-12)
        assert math.isclose(s3["realized_pnl"], 0.0, abs_tol=1e-12)

        # Fill 4: Sell 0.40 BTC @ $61,000.0, Taker (+0.0004 fee) -> PARTIAL CLOSE
        # INVARIANT: avg_entry_price MUST REMAIN 60310.0!
        ok4 = ledger.record_fill(fill_side=-1, fill_qty=0.40, fill_price=61000.0, fee_rate=0.0004, is_maker=False, timestamp_ns=t0 + 3000)
        assert ok4 is True
        s4 = ledger.get_state()
        assert math.isclose(s4["net_qty"], 0.60, abs_tol=1e-12)
        assert math.isclose(s4["avg_entry_price"], 60310.0, abs_tol=1e-12)
        # Realized PnL: 0.40 * (61000 - 60310) = +276.0
        assert math.isclose(s4["realized_pnl"], 276.0, abs_tol=1e-12)

        # Fill 5: Sell 0.60 BTC @ $61,500.0, Maker (-0.0001 rebate) -> FINAL CLOSE TO FLAT
        ok5 = ledger.record_fill(fill_side=-1, fill_qty=0.60, fill_price=61500.0, fee_rate=-0.0001, is_maker=True, timestamp_ns=t0 + 4000)
        assert ok5 is True
        s5 = ledger.get_state()
        # Additional rPnL: 0.60 * (61500 - 60310) = +714.0
        # Total Realized PnL: 276.0 + 714.0 = +990.0
        assert math.isclose(s5["realized_pnl"], 990.0, abs_tol=1e-12)
        # Net Fees: -1.20 + 7.224 - 3.025 + 9.760 - 3.690 = 9.069
        assert math.isclose(s5["total_fees"], 9.069, abs_tol=1e-12)
        # Net rPnL: 990.0 - 9.069 = 980.931
        assert math.isclose(s5["net_realized_pnl"], 980.931, abs_tol=1e-12)


class TestZeroPositionStateResetAndDustCleanliness:
    """Verifies that flat positions clean up floating-point dust (1e-16) and reset all metrics."""

    def test_floating_point_dust_elimination_and_fresh_entry(self):
        ledger = FastPositionVwapLedger(lot_size=1e-8)
        t0 = 1700000000000000000

        # Simulate IEEE-754 subtraction dust: 0.1 + 0.2 - 0.3 = 5.551115123125783e-17
        ledger.record_fill(fill_side=1, fill_qty=0.1, fill_price=50000.0, fee_rate=0.0, is_maker=False, timestamp_ns=t0)
        ledger.record_fill(fill_side=1, fill_qty=0.2, fill_price=50000.0, fee_rate=0.0, is_maker=False, timestamp_ns=t0 + 100)
        ledger.record_fill(fill_side=-1, fill_qty=0.3, fill_price=50000.0, fee_rate=0.0, is_maker=False, timestamp_ns=t0 + 200)

        # State must be clean flat with exact zeros
        st = ledger.get_state()
        assert st["is_flat"] is True
        assert st["net_qty"] == 0.0
        assert st["net_lots"] == 0
        assert st["avg_entry_price"] == 0.0
        assert st["gross_notional"] == 0.0
        assert st["open_timestamp_ns"] == 0

        # Now open a new trade on SOL @ $150.0
        ledger.record_fill(fill_side=1, fill_qty=2.0, fill_price=150.0, fee_rate=0.0004, is_maker=False, timestamp_ns=t0 + 1000)
        st_new = ledger.get_state()
        assert st_new["is_flat"] is False
        assert math.isclose(st_new["net_qty"], 2.0, abs_tol=1e-12)
        # Entry price MUST be pristine 150.0, not biased by residual dust or prior $50k trade!
        assert math.isclose(st_new["avg_entry_price"], 150.0, abs_tol=1e-12)
        assert st_new["open_timestamp_ns"] == t0 + 1000
