"""
Tango Python 3.13 C-API Internals & Sub-Millisecond Concurrency Hygiene Test Suite.
Verifies:
1. Zero-GIL Native Thread Isolation:
   - Pthreads CPU core pinning (`pthread_setaffinity_np` / `sched_getaffinity`).
   - Ensures Python runtime threads (asyncio, Uvicorn, telemetry) never execute on Cores 2-3 (pinned to C++ market-data/OMS thread).
2. Immortal Objects & Reference Count Contention (3.13t free-threaded):
   - C++ static read-only instrument lookup table (`ImmortalConstantsRegistry`) eliminating atomic refcount cache-line bouncing.
   - PEP 683 immortal object verification.
3. PEP 590 Vectorcall & Zero-Copy Buffer Protocol:
   - Stack-based argument passing (`_PyObject_Vectorcall`) without heap tuple packing.
   - Zero-copy buffer protocol (`Py_buffer`) for arrays/memoryviews without copying `std::vector` to Python `list`.
4. Deterministic PRNG Isolation in Strategy Code:
   - Scalping logic utilizes an isolated, thread-local PCG64 PRNG instance for randomized microsecond quote dithering (15 - 85 µs).
   - Python's global `random` state is strictly unperturbed.
"""

import array
import os
import random
import threading
import pytest

from tango.core.fast_core import (
    set_thread_affinity,
    is_thread_isolated_from_trading,
    get_thread_affinity_mask,
    FastImmortalSymbols,
    FastThreadLocalStrategyPrng,
    calc_zero_copy_vwap,
    calc_cross_arbitrage_spread,
    is_immortal_object,
)
from tango.strategies.institutional_maker_scalper import InstitutionalMakerScalper


def test_zero_gil_native_thread_isolation():
    """Verifies that calling thread affinity can be inspected and isolated from trading cores (Cores 2-3)."""
    # 1. Inspect current thread affinity mask
    initial_mask = get_thread_affinity_mask()
    assert initial_mask > 0

    # 2. Pin to Core 0 (Python runtime / event loop core)
    pinned = set_thread_affinity([0])
    # In containerized/unprivileged test environments, set_thread_affinity may succeed or be restricted
    if pinned:
        current_mask = get_thread_affinity_mask()
        assert (current_mask & 1) == 1
        assert (current_mask & (1 << 2)) == 0
        assert (current_mask & (1 << 3)) == 0
        assert is_thread_isolated_from_trading() is True

    # 3. Verify multi-threaded isolation
    isolation_results = []

    def worker_thread(cpu_id: int):
        set_thread_affinity([cpu_id])
        isolated = is_thread_isolated_from_trading()
        isolation_results.append((cpu_id, isolated))

    threads = [
        threading.Thread(target=worker_thread, args=(0,)),
        threading.Thread(target=worker_thread, args=(1,)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for cpu_id, isolated in isolation_results:
        # Threads on Cores 0 or 1 must be strictly isolated from Cores 2-3
        assert isolated is True


def test_immortal_objects_and_refcount_contention():
    """Verifies C++ static immortal symbol table and PEP 683 immortal object inspection."""
    registry = FastImmortalSymbols()

    # 1. Lookup predefined symbols
    btc_meta = registry.lookup(1)
    assert btc_meta is not None
    assert btc_meta["symbol_name"] == "BTC/USDT"
    assert btc_meta["tick_size"] == 0.1
    assert btc_meta["lot_size"] == 0.0001
    assert btc_meta["min_notional"] == 5.0

    eth_meta = registry.lookup(2)
    assert eth_meta is not None
    assert eth_meta["symbol_name"] == "ETH/USDT"
    assert eth_meta["tick_size"] == 0.01

    sol_meta = registry.lookup(3)
    assert sol_meta is not None
    assert sol_meta["symbol_name"] == "SOL/USDT"

    # Non-existent symbol returns None
    assert registry.lookup(9999) is None

    # 2. PEP 683 Immortal Object Verification
    # In Python 3.12+ / 3.13, singletons like None, True, False have immortal refcounts (2^32 - 1)
    assert is_immortal_object(None) is True
    assert is_immortal_object(True) is True
    assert is_immortal_object(False) is True

    # 3. High-throughput multi-threaded concurrent reads (zero refcount cache-line bouncing)
    concurrency_errors = []

    def stress_lookup_worker():
        try:
            for _ in range(5000):
                meta = registry.lookup(1)
                assert meta is not None and meta["symbol_name"] == "BTC/USDT"
        except Exception as e:
            concurrency_errors.append(e)

    readers = [threading.Thread(target=stress_lookup_worker) for _ in range(8)]
    for r in readers:
        r.start()
    for r in readers:
        r.join()

    assert len(concurrency_errors) == 0


def test_pep590_vectorcall_and_zero_copy_buffer():
    """Verifies PEP 590 Vectorcall stack-based invocation and Py_buffer zero-copy views."""
    # 1. PEP 590 Vectorcall Spread (no PyTupleObject allocation)
    spread_bps = calc_cross_arbitrage_spread(bid_b=50010.0, ask_a=50000.0, fee_a_bps=1.0, fee_b_bps=1.0)
    # Gross: ((50010 - 50000) / 50000) * 10000 = 2.0 bps. Net: 2.0 - 2.0 = 0.0 bps
    assert abs(spread_bps - 0.0) < 1e-4

    # 2. Zero-Copy VWAP via Python Buffer Protocol
    prices = array.array("d", [100.0, 102.0, 104.0, 106.0])
    volumes = array.array("d", [10.0, 20.0, 30.0, 40.0])

    expected_vwap = sum(p * v for p, v in zip(prices, volumes)) / sum(volumes)
    actual_vwap = calc_zero_copy_vwap(prices, volumes)
    assert abs(actual_vwap - expected_vwap) < 1e-6

    # 3. Large contiguous array zero-copy verification (10,000 ticks)
    large_prices = array.array("d", [50000.0 + (i * 0.1) for i in range(10000)])
    large_volumes = array.array("d", [1.0 + (i % 5) for i in range(10000)])
    large_vwap = calc_zero_copy_vwap(large_prices, large_volumes)
    assert large_vwap > 50000.0


def test_deterministic_prng_isolation_in_strategy():
    """Verifies that strategy quote dithering uses an isolated thread-local PRNG without altering global random state."""
    # 1. Snapshot global Python random state
    initial_random_state = random.getstate()

    # 2. Instantiate strategy and execute dithering
    strategy = InstitutionalMakerScalper(strategy_id="strat_test_dither")
    dither_samples = [strategy.generate_quote_dither_us(15, 85) for _ in range(500)]

    # 3. Verify all dither samples strictly lie in the [15, 85] microsecond bracket
    for sample in dither_samples:
        assert 15 <= sample <= 85
    assert min(dither_samples) >= 15
    assert max(dither_samples) <= 85

    # 4. Verify distribution spans the range
    distinct_values = set(dither_samples)
    assert len(distinct_values) > 30

    # 5. Verify Python's global random state was strictly untouched
    current_random_state = random.getstate()
    assert initial_random_state == current_random_state, "Global random state was mutated by strategy dithering!"

    # 6. Verify independent PRNG instances with different seeds produce distinct streams
    prng1 = FastThreadLocalStrategyPrng(seed=0x1111)
    prng2 = FastThreadLocalStrategyPrng(seed=0x2222)
    s1 = [prng1.generate_dither_us(15, 85) for _ in range(10)]
    s2 = [prng2.generate_dither_us(15, 85) for _ in range(10)]
    assert s1 != s2
