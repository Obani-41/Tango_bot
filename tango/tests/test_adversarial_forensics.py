"""
Tango Adversarial Microstructure & Smart Order Routing (SOR) Forensics Test Suite.
Verifies:
1. Quote-Stuffing & Spoofing Immunity:
   - Filters ephemeral sub-millisecond top-of-book flickers (< 2ms with zero trades).
   - Dampens levels with excessive Cancellation-to-Trade Ratio (CTR).
2. Order Footprint & Child-Order Randomization:
   - Non-deterministic sizing (e.g. 0.483 BTC instead of repeating 0.500 BTC) within configurable bounds.
   - Non-periodic quote refresh intervals breaking spectral autocorrelation.
3. Cross-Venue Lead-Lag / Basis Divergence Guard:
   - Simultaneously tracks perpetual swap and spot constituent index feeds.
   - Computes rolling Welford basis statistics and trips circuit breaker on +/- 3.0-sigma decoupling.
4. Hidden / Iceberg Liquidity Detection:
   - Correlates trade tape executions against visible L2 book depth (executed_qty > visible_depth).
   - Flags active iceberg walls and estimates hidden reserve size.
5. Fee-Tier Cliff Protection:
   - Tracks 30-day rolling trading volume against exchange VIP maker/taker tiers.
   - Triggers pre-cliff warning when volume nears a downgrade boundary, protecting marginal strategies from fee bleeding.
"""

from decimal import Decimal
from datetime import datetime, timezone
import pytest
from tango.core.fast_core import (
    FastAntiSpoofFlickerFilter,
    randomize_child_order_size,
    randomize_refresh_interval_ms,
    FastCrossVenueBasisGuard,
    FastIcebergDetector,
    FastFeeTierCliffTracker,
)
from tango.strategies.futures_scalper import FuturesBasisScalper
from tango.strategies.obi_microprice_scalper import OBIMicroPriceScalper
from tango.core.models import OrderBook, OrderBookLevel


def test_quote_stuffing_and_spoofing_immunity():
    """Verifies that ephemeral sub-2ms flickers with zero trades are filtered from OBI / micro-price."""
    flicker_filter = FastAntiSpoofFlickerFilter(min_persist_ms=2.0)

    # 1. Inject genuine bid that arrived at t = 1,000,000 ns (1.0 ms)
    flicker_filter.update(is_bid=True, price=65000.0, qty=1.5, timestamp_ns=1000000, is_cancel=False)

    # 2. Inject spoof bid wall of 25.0 BTC at t = 3,000,000 ns, canceled at t = 4,200,000 ns (< 1.2 ms lifetime, 0 trades)
    flicker_filter.update(is_bid=True, price=65000.5, qty=25.0, timestamp_ns=3000000, is_cancel=False)
    flicker_filter.update(is_bid=True, price=65000.5, qty=0.0, timestamp_ns=4200000, is_cancel=True)

    # 3. Inject genuine ask at t = 1,000,000 ns
    flicker_filter.update(is_bid=False, price=65002.0, qty=1.5, timestamp_ns=1000000, is_cancel=False)

    # Evaluate at t = 6,000,000 ns (6.0 ms)
    book_stats = flicker_filter.compute_filtered(current_time_ns=6000000)

    # Spoof flicker must be detected and filtered
    assert book_stats["spoofs_filtered"] == 1
    # Filtered OBI must reflect only genuine depth (1.5 bid vs 1.5 ask -> OBI = 0.0)
    assert abs(book_stats["filtered_obi"] - 0.0) < 1e-4
    # Filtered micro-price must reflect 65001.0, not skewed by fake 25 BTC wall
    assert abs(book_stats["filtered_micro_price"] - 65001.0) < 1e-2


def test_order_footprint_and_child_order_randomization():
    """Verifies non-deterministic child order sizing and interval jittering to break HFT fingerprinting."""
    base_qty = 0.500
    lot_size = 0.001

    # Generate 50 randomized child order slices
    dithered_sizes = [
        randomize_child_order_size(base_qty, min_pct=-0.035, max_pct=0.035, lot_size=lot_size, seed=i * 7919)
        for i in range(50)
    ]

    # Verify that sizes are dithered around 0.500 within +/- 3.5% (0.4825 to 0.5175)
    for s in dithered_sizes:
        assert 0.482 <= s <= 0.518
        # Snapped to lot size precision
        assert abs(round(s / lot_size) * lot_size - s) < 1e-6

    # Verify sizes are not all identical 0.500 (breaks algorithmic round-lot fingerprint)
    distinct_sizes = set(dithered_sizes)
    assert len(distinct_sizes) >= 15
    assert 0.500 not in distinct_sizes or len(distinct_sizes) > 10

    # Verify refresh interval jittering (250 ms +/- 35 ms)
    dithered_intervals = [
        randomize_refresh_interval_ms(base_ms=250.0, jitter_range_ms=35.0, seed=i * 9871)
        for i in range(50)
    ]
    for iv in dithered_intervals:
        assert 215.0 <= iv <= 285.0
    assert len(set(dithered_intervals)) > 20


def test_cross_venue_lead_lag_basis_divergence_guard():
    """Verifies that basis decoupling beyond +/- 3-sigma trips the circuit breaker and halts perp entries."""
    guard = FastCrossVenueBasisGuard(max_basis_bps=50.0, max_zscore=3.0, window_size=60)

    # 1. Establish normal baseline basis between BTCUSDT-PERP and Spot index (e.g. ~ +1.0 bps basis)
    for i in range(30):
        perp_p = 60000.0 + (i % 3) * 0.2
        spot_p = 60000.0
        guard.update(perp_price=perp_p, spot_price=spot_p, timestamp_ns=1000000 + i * 100000)

    normal_check = guard.check()
    assert normal_check["is_halted"] is False
    assert abs(normal_check["current_zscore"]) < 3.0

    # 2. Simulate violent liquidation cascade: perp decouples to 60400 (basis +66.7 bps, > 3 sigma)
    guard.update(perp_price=60400.0, spot_price=60000.0, timestamp_ns=5000000)

    decoupled_check = guard.check()
    assert decoupled_check["is_halted"] is True
    assert decoupled_check["current_zscore"] > 3.0
    assert decoupled_check["current_basis_bps"] > 50.0

    # 3. Test strategy integration: FuturesBasisScalper must suppress signals while basis is halted
    scalper = FuturesBasisScalper(symbols=["BTC-PERP"])
    scalper.on_start()
    scalper.basis_guard.update(perp_price=60400.0, spot_price=60000.0, timestamp_ns=5000000)

    dummy_book = OrderBook(
        symbol="BTC-PERP",
        timestamp=datetime.now(timezone.utc),
        bids=[OrderBookLevel(price=Decimal("60400"), quantity=Decimal("100"))],
        asks=[OrderBookLevel(price=Decimal("60401"), quantity=Decimal("1"))],
    )
    sig = scalper.on_order_book(dummy_book)
    # Signal must be blocked by the basis circuit breaker
    assert sig is None


def test_hidden_iceberg_liquidity_detection():
    """Verifies trade tape vs L2 depth correlation to detect hidden iceberg reload walls."""
    detector = FastIcebergDetector(threshold_multiplier=1.5)

    # 1. Displayed L2 depth at price 65000.0 is 1.0 BTC
    detector.on_book_update(is_bid=True, price=65000.0, visible_qty=1.0)
    check1 = detector.check_level(65000.0)
    assert check1["has_iceberg"] is False

    # 2. Small execution occurs (0.5 BTC)
    detector.on_trade(is_bid=True, price=65000.0, executed_qty=0.5)
    check2 = detector.check_level(65000.0)
    assert check2["has_iceberg"] is False

    # 3. Multiple cumulative fills totaling 4.5 BTC execute at 65000.0,
    # while visible displayed quantity remains 1.0 BTC (hidden wall reloading!)
    detector.on_trade(is_bid=True, price=65000.0, executed_qty=4.0)
    detector.on_book_update(is_bid=True, price=65000.0, visible_qty=1.0)

    # 4. Iceberg Invariant: 4.5 BTC executed > 1.5x of 1.0 BTC visible depth
    check3 = detector.check_level(65000.0)
    assert check3["has_iceberg"] is True
    assert check3["est_hidden_qty"] >= 3.5


def test_fee_tier_cliff_protection():
    """Verifies 30-day volume accumulation, VIP tier transitions, and pre-cliff warning alerting."""
    tracker = FastFeeTierCliffTracker(warning_buffer_pct=10.0)

    # 1. VIP 0 state (< $1M volume)
    tracker.set_rolling_volume(500000.0)
    status0 = tracker.get_status()
    assert status0["current_tier"] == 0
    assert status0["maker_fee_bps"] == 2.0
    assert status0["taker_fee_bps"] == 4.0
    assert status0["is_cliff_warning"] is False

    # 2. Reached VIP 1 ($1.05M volume, which is within 10% buffer of falling back to $1.0M cliff)
    tracker.set_rolling_volume(1050000.0)
    status1 = tracker.get_status()
    assert status1["current_tier"] == 1
    assert status1["maker_fee_bps"] == 1.2
    assert status1["taker_fee_bps"] == 3.5
    assert status1["dist_to_cliff_pct"] == 5.0
    # Must trigger pre-cliff alert to warn of fee hike back to VIP 0
    assert status1["is_cliff_warning"] is True

    # 3. Healthy VIP 1 ($1.8M volume, 80% surplus above $1M threshold)
    tracker.set_rolling_volume(1800000.0)
    status2 = tracker.get_status()
    assert status2["current_tier"] == 1
    assert status2["is_cliff_warning"] is False
    assert status2["dist_to_cliff_pct"] == 80.0
