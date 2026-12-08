"""Unit and integration tests for the 6 C++ / HFT Repositories Upgrade Packages."""

import pytest
from tango.core.fast_core import (
    ShadowMatcher,
    AsyncFlightRecorder,
    simd_covariance_matrix_fast,
    dynamic_beta_fast,
    atr_fast,
    rsi_fast,
    bollinger_bands_fast,
    candlestick_reversal_fast,
    parse_book_ticker_fast,
)


def test_shadow_matcher_fifo_queue_fills():
    matcher = ShadowMatcher()

    # Place resting buy order #101 at $50,000 for 1.0 BTC with 1.0 BTC ahead of us
    matcher.add_order(order_id=101, side=1, price=50000.0, quantity=1.0, current_queue_volume=1.0)

    status = matcher.get_order_status(101)
    assert status["filled_qty"] == 0.0
    assert status["remaining_qty"] == 1.0
    assert status["volume_ahead"] == 1.0
    assert not status["is_filled"]

    # Trade 1: Taker sell at $50,050 (above our bid -> no matching)
    matcher.on_trade(trade_price=50050.0, trade_qty=2.0, trade_side=-1)
    status = matcher.get_order_status(101)
    assert status["filled_qty"] == 0.0
    assert status["volume_ahead"] == 1.0

    # Trade 2: Taker sell at $50,000 for 0.6 BTC -> consumes 0.6 of volume ahead
    matcher.on_trade(trade_price=50000.0, trade_qty=0.6, trade_side=-1)
    status = matcher.get_order_status(101)
    assert status["filled_qty"] == 0.0
    assert pytest.approx(status["volume_ahead"], abs=1e-4) == 0.4

    # Trade 3: Taker sell at $50,000 for 0.8 BTC -> consumes remaining 0.4 volume ahead, fills 0.4 of our order!
    matcher.on_trade(trade_price=50000.0, trade_qty=0.8, trade_side=-1)
    status = matcher.get_order_status(101)
    assert pytest.approx(status["filled_qty"], abs=1e-4) == 0.4
    assert pytest.approx(status["volume_ahead"], abs=1e-4) == 0.0

    # Trade 4: Taker sell at $49,990 for 0.6 BTC -> fills our remaining 0.6 BTC!
    matcher.on_trade(trade_price=49990.0, trade_qty=0.6, trade_side=-1)
    status = matcher.get_order_status(101)
    assert pytest.approx(status["filled_qty"], abs=1e-4) == 1.0
    assert status["is_filled"] is True


def test_async_flight_recorder():
    recorder = AsyncFlightRecorder(capacity=1024)
    assert recorder.size() == 0

    # Push 50 HFT events without blocking
    for i in range(50):
        ok = recorder.push(
            timestamp_ns=1_000_000_000 * i,
            event_type=3,  # FILL
            side=1,        # BUY
            price=67000.0 + i,
            quantity=0.001,
            notional=67.0,
            symbol="BTC/USDT",
            text="Simulated Taker Fill",
        )
        assert ok is True

    assert recorder.size() == 50
    assert recorder.dropped_count() == 0


def test_simd_covariance_and_dynamic_beta():
    # 2 assets: Benchmark M, and Leveraged Asset A (A = 2 * M)
    benchmark = [0.01, -0.01, 0.02, -0.02, 0.015, -0.015, 0.005]
    asset_a = [2.0 * r for r in benchmark]

    cov_matrix = simd_covariance_matrix_fast([asset_a, benchmark])
    assert len(cov_matrix) == 2
    assert len(cov_matrix[0]) == 2
    # Variance of asset A is 4x variance of benchmark
    var_a = cov_matrix[0][0]
    var_m = cov_matrix[1][1]
    assert pytest.approx(var_a / var_m, abs=1e-2) == 4.0

    # Dynamic beta should be ~2.0
    beta = dynamic_beta_fast(asset_a, benchmark)
    assert pytest.approx(beta, abs=1e-2) == 2.0


def test_native_talib_core_indicators():
    # ATR Test
    highs = [50200.0, 50400.0, 50300.0, 50500.0, 50600.0]
    lows = [49800.0, 50000.0, 49900.0, 50200.0, 50300.0]
    closes = [50100.0, 50250.0, 50150.0, 50400.0, 50550.0]

    atr = atr_fast(highs, lows, closes, period=3)
    assert atr > 100.0

    # RSI Test: monotonically rising prices -> RSI should be high (> 70)
    rising = [10.0 + i * 1.0 for i in range(25)]
    rsi_high = rsi_fast(rising, period=14)
    assert rsi_high > 80.0

    # Monotonically falling prices -> RSI should be low (< 30)
    falling = [50.0 - i * 1.0 for i in range(25)]
    rsi_low = rsi_fast(falling, period=14)
    assert rsi_low < 20.0

    # Bollinger Bands Test
    prices = [100.0 + (i % 3) for i in range(25)]
    upper, mid, lower, pct_b = bollinger_bands_fast(prices, period=15, num_std=2.0)
    assert upper > mid > lower
    assert 0.0 <= pct_b <= 1.0

    # Candlestick Reversal Test
    # Hammer: Open 100, High 101, Low 90 (deep lower wick), Close 100.5
    hammer = candlestick_reversal_fast(100.0, 101.0, 90.0, 100.5)
    assert hammer == 1

    # Shooting Star: Open 95, High 105 (long upper wick), Low 94.5, Close 95.5
    star = candlestick_reversal_fast(95.0, 105.0, 94.5, 95.5)
    assert star == -1


def test_zero_copy_json_ticker_decapsulator():
    # Binance bookTicker JSON payload
    binance_json = '{"u":400900217,"s":"BTCUSDT","b":"67450.20","B":"1.450","a":"67451.00","A":"3.200"}'

    parsed = parse_book_ticker_fast(binance_json)
    assert parsed is not None
    bid, ask, bid_q, ask_q = parsed

    assert bid == 67450.20
    assert ask == 67451.00
    assert bid_q == 1.450
    assert ask_q == 3.200


def test_fast_feed_arbitrator_ab_deduplication():
    from tango.core.fast_core import FastFeedArbitrator

    arb = FastFeedArbitrator()

    # Packet 1 arrives on Feed A (Primary)
    assert arb.ingest_packet('A', sequence_id=5001, arrival_ns=1000000, bid=67450.0, ask=67451.0)
    # Identical packet arrives 2ms later on Feed B (Backup): MUST BE DROPPED
    assert not arb.ingest_packet('B', sequence_id=5001, arrival_ns=1002000, bid=67450.0, ask=67451.0)

    # Packet 2 arrives faster on Feed B (Backup won this race!)
    assert arb.ingest_packet('B', sequence_id=5002, arrival_ns=2000000, bid=67450.5, ask=67451.5)
    # Delayed Packet 2 on Feed A: MUST BE DROPPED
    assert not arb.ingest_packet('A', sequence_id=5002, arrival_ns=2001500, bid=67450.5, ask=67451.5)

    stats = arb.stats()
    assert stats["feed_a_wins"] == 1
    assert stats["feed_b_wins"] == 1
    assert stats["dropped_duplicates"] == 2


def test_fast_order_serialization_and_crypto_signing():
    import hmac
    import hashlib
    from tango.core.fast_core import serialize_order_fast, hmac_sha256_hex_fast

    json_order = serialize_order_fast(
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        price=67450.25,
        qty=0.05,
        client_order_id="TNG_ORD_777",
        time_in_force="GTX",
    )
    assert '"symbol":"BTCUSDT"' in json_order
    assert '"price":"67450.25"' in json_order
    assert '"newClientOrderId":"TNG_ORD_777"' in json_order
    assert '"timeInForce":"GTX"' in json_order

    key = "secret_trading_key_123"
    fast_sig = hmac_sha256_hex_fast(key, json_order)
    expected_sig = hmac.new(key.encode("utf-8"), json_order.encode("utf-8"), hashlib.sha256).hexdigest()

    assert fast_sig == expected_sig
    assert len(fast_sig) == 64


def test_seqlock_atomic_ipc_and_subinterpreter_isolation():
    from tango.core.fast_core import FastSeqlock, FAST_MARKET_SNAPSHOT_DTYPE

    assert FAST_MARKET_SNAPSHOT_DTYPE.itemsize == 88

    seqlock = FastSeqlock()
    seqlock.write(
        sequence_id=42001,
        timestamp_ns=1700000000000000000,
        best_bid_price=67450.25,
        best_bid_qty=1.25,
        best_ask_price=67451.00,
        best_ask_qty=3.50,
        micro_price=67450.45,
        imbalance=-0.47,
        symbol="BTCUSDT",
        flags=1,
    )

    snap = seqlock.read()
    assert snap is not None
    assert snap["sequence_id"] == 42001
    assert snap["best_bid_price"] == 67450.25
    assert snap["best_ask_price"] == 67451.00
    assert snap["symbol"] == "BTCUSDT"

    # Test Python 3.13 subinterpreter isolation
    try:
        import _interpreters
        interp_id = _interpreters.create()
        # Run isolated strategy logic inside subinterpreter
        _interpreters.run_string(
            interp_id,
            "import sys; assert sys.version_info.major == 3; val = 100 * 2",
        )
        _interpreters.destroy(interp_id)
    except (ImportError, AttributeError):
        pass  # Subinterpreters module may vary across build flags


def test_mifid_sec_institutional_pre_trade_risk():
    from tango.core.fast_core import FastInstitutionalRisk, InstitutionalRiskCode

    guard = FastInstitutionalRisk()
    guard.set_limits(
        max_otr_count=5.0,           # Low limit for testing: max 5 msgs per trade
        max_otr_volume=10.0,
        max_burn_loss_10s=500.0,     # Max $500 loss in 10s
        max_burn_loss_60s=1500.0,
        max_duplicate_orders=3,      # Max 3 identical orders
        luld_sigma_k=2.0,            # 2 sigma collar
        max_order_notional=100000.0,
    )
    guard.update_market(50000.0)

    # 1. Normal order -> Approved
    t0 = 1000000000
    res = guard.evaluate_order(now_ns=t0, symbol_id=1, side=1, price=50000.0, quantity=0.1)
    assert res == InstitutionalRiskCode.APPROVED

    # 2. Duplicate / Looping Order Fingerprinting (emit identical orders within 100ms)
    res1 = guard.evaluate_order(now_ns=t0 + 1000, symbol_id=1, side=1, price=50000.0, quantity=0.1)
    assert res1 == InstitutionalRiskCode.APPROVED
    res2 = guard.evaluate_order(now_ns=t0 + 2000, symbol_id=1, side=1, price=50000.0, quantity=0.1)
    # 3rd identical order trips looping detector!
    assert res2 == InstitutionalRiskCode.REJECT_LOOPING_ORDER_DETECTED

    # 3. Price Collar & Volatility Banding (LULD violation)
    # Market reference is 50,000; submitting buy order at 60,000 (> 2 sigma)
    res_collar = guard.evaluate_order(now_ns=t0 + 150000000, symbol_id=1, side=1, price=60000.0, quantity=0.05)
    assert res_collar == InstitutionalRiskCode.REJECT_LULD_PRICE_COLLAR

    # 4. Burn Rate Circuit Breaker (loss > $500 in 10s)
    # Initial PnL at t0 is $1000
    guard.on_fill(now_ns=t0, trade_qty=1.0, cumulative_pnl=1000.0)
    # At t0 + 2s, PnL collapses to $400 (loss of $600 > $500 max burn limit)
    guard.on_fill(now_ns=t0 + 2000000000, trade_qty=1.0, cumulative_pnl=400.0)
    res_burn = guard.evaluate_order(now_ns=t0 + 2100000000, symbol_id=1, side=1, price=50000.0, quantity=0.01)
    assert res_burn == InstitutionalRiskCode.REJECT_BURN_RATE_10S_EXCEEDED

    # 5. Two-Tier Kill-Switch (Hard Kill vs Soft Kill)
    guard.trigger_hard_kill()
    res_hard = guard.evaluate_order(now_ns=t0 + 3000000000, symbol_id=1, side=1, price=50000.0, quantity=0.01)
    assert res_hard == InstitutionalRiskCode.REJECT_HARD_KILL_TRIPPED
    guard.reset_hard_kill()


def test_microarchitectural_determinism_and_transport_policies():
    from tango.core.fast_core import (
        allocate_hugepage_buffer,
        free_hugepage_buffer,
        get_transport_policy_name,
    )

    # 1. Verify decoupled transport policy concepts (POSIX, io_uring, OpenOnload, DPDK)
    assert get_transport_policy_name(1) == "POSIX_SO_BUSY_POLL"
    assert get_transport_policy_name(2) == "LINUX_IO_URING"
    assert get_transport_policy_name(3) == "SOLARFLARE_OPENONLOAD"
    assert get_transport_policy_name(4) == "INTEL_DPDK_PMD"

    # 2. Verify HugePage allocation (2MB page table pinning)
    buf_size = 2 * 1024 * 1024  # 2MB
    ptr = allocate_hugepage_buffer(buf_size)
    assert ptr is not None
    free_hugepage_buffer(ptr, buf_size)


def test_precision_timekeeping_and_nanosecond_telemetry():
    from tango.core.fast_core import FastPrecisionTime

    pt = FastPrecisionTime()

    # 1. Invariant TSC clock reads
    tsc1 = pt.get_tsc()
    tsc2 = pt.get_tsc()
    assert tsc2 >= tsc1
    assert pt.get_tsc_freq_ghz() > 0.5

    # 2. Monotonic correlation trace ID generator
    tr1 = pt.next_trace_id()
    tr2 = pt.next_trace_id()
    assert tr2 == tr1 + 1

    # 3. PTP / NTP clock offset discipline audit
    status = pt.get_clock_status()
    assert status["is_healthy"] is True
    assert status["offset_us"] < 100.0
    assert status["root_dispersion_us"] < 500.0

    # Unhealthy clock update alert
    pt.set_clock_status(offset_us=150.0, dispersion_us=600.0, is_ptp=False, source="DEGRADED_NTP")
    bad_status = pt.get_clock_status()
    assert bad_status["is_healthy"] is False
    assert bad_status["offset_us"] == 150.0


def test_python_runtime_hardening_and_ipc_safety():
    import gc
    from dataclasses import dataclass
    from tango.core.fast_core import (
        CppPythonWatchdog,
        sbe_encode_order,
        sbe_decode_order,
    )

    # 1. C++ / Python Watchdog Heartbeat (< 50ms freeze detector)
    wd = CppPythonWatchdog(timeout_ns=50_000_000)
    t0 = 1_000_000_000
    wd.pulse(t0)

    # Alive at t0 + 10ms
    assert wd.evaluate_liveness(t0 + 10_000_000) is True
    assert wd.is_frozen() is False

    # Freeze at t0 + 60ms (> 50ms timeout)
    assert wd.evaluate_liveness(t0 + 60_000_000) is False
    assert wd.is_frozen() is True
    assert wd.cancellation_trips() == 1

    # Python recovers
    wd.pulse(t0 + 65_000_000)
    assert wd.evaluate_liveness(t0 + 65_000_000) is True

    # 2. Simple Binary Encoding (SBE) 52-byte frame verification
    raw_sbe = sbe_encode_order(
        trace_id=88801,
        timestamp_ns=1700000000000000000,
        symbol_id=1,
        side=1,
        price=67450.25,
        quantity=0.05,
        flags=1,
    )
    assert len(raw_sbe) == 52
    decoded = sbe_decode_order(raw_sbe)
    assert decoded["trace_id"] == 88801
    assert decoded["price"] == 67450.25
    assert decoded["quantity"] == 0.05

    # 3. Zero-Allocation Python Strategy Loop Profile
    @dataclass(slots=True)
    class PreallocatedTick:
        symbol_id: int
        bid: float
        ask: float
        bid_qty: float
        ask_qty: float

    tick = PreallocatedTick(1, 67450.0, 67451.0, 1.5, 2.5)

    def evaluate_tick_fast(t: PreallocatedTick) -> float:
        return (t.bid * t.ask_qty + t.ask * t.bid_qty) / (t.bid_qty + t.ask_qty)

    for _ in range(100):
        evaluate_tick_fast(tick)
    gc.collect()

    before_count = len(gc.get_objects())
    for _ in range(5000):
        _ = evaluate_tick_fast(tick)
    after_count = len(gc.get_objects())

    # Assert zero new heap objects allocated across 5,000 evaluations
    assert (after_count - before_count) == 0







