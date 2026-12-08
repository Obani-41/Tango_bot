#!/usr/bin/env python3
"""
Tango HFT Micro-Benchmark & Latency Profiler.
Measures execution speeds, operation latency (nanoseconds/microseconds),
and throughput of C++ accelerated primitives vs Python baselines.
"""

import time
import os
import sys
from decimal import Decimal
import json

try:
    import orjson
except ImportError:
    orjson = None

# Cross-platform workspace path & auto-switch to .venv if present
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

venv_py_unix = os.path.join(ROOT_DIR, ".venv", "bin", "python")
venv_py_win = os.path.join(ROOT_DIR, ".venv", "Scripts", "python.exe")
target_venv_py = venv_py_win if sys.platform == "win32" else venv_py_unix
if os.path.exists(target_venv_py) and sys.executable != target_venv_py and "TANGO_VENV_ACTIVE" not in os.environ:
    os.environ["TANGO_VENV_ACTIVE"] = "1"
    os.execv(target_venv_py, [target_venv_py] + sys.argv)

from tango.core.fast_core import (
    is_native_accelerated,
    calc_micro_price,
    calc_order_book_imbalance,
    calc_avellaneda_stoikov,
    FastNativeRingBuffer,
)


def benchmark_micro_price(iterations: int = 200_000):
    print(f"\n--- 1. Micro-Price Calculation ({iterations:,} iterations) ---")
    p_bid, q_bid, p_ask, q_ask = 67000.0, 3.5, 67005.0, 1.2

    # Baseline Python
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        tot = q_bid + q_ask
        _ = ((q_bid * p_ask) + (q_ask * p_bid)) / tot
    t_py = time.perf_counter_ns() - t0
    ns_py = t_py / iterations

    # C++ Fast Core
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        _ = calc_micro_price(p_bid, q_bid, p_ask, q_ask)
    t_cpp = time.perf_counter_ns() - t0
    ns_cpp = t_cpp / iterations

    print(f"  Pure Python:     {ns_py:6.2f} ns/op ({iterations / (t_py / 1e9):,.0f} ops/sec)")
    print(f"  C++ Accelerated: {ns_cpp:6.2f} ns/op ({iterations / (t_cpp / 1e9):,.0f} ops/sec)")
    print(f"  Speedup Factor:  {ns_py / max(ns_cpp, 1.0):.2f}x faster")


def benchmark_order_book_imbalance(iterations: int = 100_000):
    print(f"\n--- 2. Order Book Imbalance (OBI depth=5, {iterations:,} iterations) ---")
    bids = [10.5, 8.2, 6.0, 4.5, 2.1]
    asks = [3.2, 4.1, 5.5, 7.8, 9.0]

    # Baseline Python
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        b_sum = sum(bids)
        a_sum = sum(asks)
        tot = b_sum + a_sum
        _ = (b_sum - a_sum) / tot if tot > 0 else 0.0
    t_py = time.perf_counter_ns() - t0
    ns_py = t_py / iterations

    # C++ Fast Core
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        _ = calc_order_book_imbalance(bids, asks, 5)
    t_cpp = time.perf_counter_ns() - t0
    ns_cpp = t_cpp / iterations

    print(f"  Pure Python:     {ns_py:6.2f} ns/op ({iterations / (t_py / 1e9):,.0f} ops/sec)")
    print(f"  C++ Accelerated: {ns_cpp:6.2f} ns/op ({iterations / (t_cpp / 1e9):,.0f} ops/sec)")
    print(f"  Speedup Factor:  {ns_py / max(ns_cpp, 1.0):.2f}x faster")


def benchmark_json_serialization(iterations: int = 100_000):
    print(f"\n--- 3. JSON Telemetry Serialization ({iterations:,} iterations) ---")
    payload = {
        "type": "TICK",
        "symbol": "BTC/USDT",
        "price": 67450.25,
        "bid": 67450.00,
        "ask": 67450.50,
        "equity": 102450.75,
        "positions_count": 3,
        "obi": 0.428,
        "latency_ms": 11.4,
    }

    # Standard json.dumps
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        _ = json.dumps(payload)
    t_json = time.perf_counter_ns() - t0
    ns_json = t_json / iterations

    # orjson.dumps
    if orjson is not None:
        t0 = time.perf_counter_ns()
        for _ in range(iterations):
            _ = orjson.dumps(payload)
        t_orjson = time.perf_counter_ns() - t0
        ns_orjson = t_orjson / iterations

        print(f"  Standard json:   {ns_json:6.2f} ns/op ({iterations / (t_json / 1e9):,.0f} ops/sec)")
        print(f"  orjson (Rust):   {ns_orjson:6.2f} ns/op ({iterations / (t_orjson / 1e9):,.0f} ops/sec)")
        print(f"  Speedup Factor:  {ns_json / max(ns_orjson, 1.0):.2f}x faster")
    else:
        print(f"  Standard json:   {ns_json:6.2f} ns/op ({iterations / (t_json / 1e9):,.0f} ops/sec)")
        print("  orjson (Rust):   Not installed (using standard json fallback)")


def benchmark_ring_buffer_vwap(iterations: int = 50_000):
    print(f"\n--- 4. Cache-Aligned Ring Buffer VWAP ({iterations:,} iterations) ---")
    rb = FastNativeRingBuffer(capacity=60)
    for i in range(60):
        rb.push(67000.0 + i, 15.0)

    t0 = time.perf_counter_ns()
    for i in range(iterations):
        rb.push(67000.0 + (i % 50), 20.0)
        _ = rb.compute_vwap()
    t_rb = time.perf_counter_ns() - iterations
    ns_rb = (time.perf_counter_ns() - t0) / iterations

    print(f"  C++ Ring Buffer: {ns_rb:6.2f} ns/op (push + compute VWAP & StDev)")
    print(f"  Throughput:      {iterations / ((ns_rb * iterations) / 1e9):,.0f} updates/sec")


def benchmark_quant_primitives(iterations: int = 200_000):
    print(f"\n--- 5. Ultra-Fast Quant Math Primitives ({iterations:,} iterations) ---")
    from tango.core.fast_core import (
        calc_ewma_volatility,
        check_adverse_selection,
        calc_cross_arbitrage_spread,
        calc_tick_momentum
    )

    # 1. EWMA Volatility
    var = 0.0004
    ret_sq = 0.0001
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        var = calc_ewma_volatility(var, ret_sq, 0.94)
    ns_ewma = (time.perf_counter_ns() - t0) / iterations
    print(f"  EWMA Volatility:     {ns_ewma:6.2f} ns/op ({iterations / (ns_ewma * iterations / 1e9):,.0f} ops/sec)")

    # 2. Adverse Selection Toxic Flow Check
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        _ = check_adverse_selection(67025.0, 67000.0, 3.0)
    ns_as = (time.perf_counter_ns() - t0) / iterations
    print(f"  Adverse Selection:   {ns_as:6.2f} ns/op ({iterations / (ns_as * iterations / 1e9):,.0f} ops/sec)")

    # 3. Cross Arbitrage Net Spread
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        _ = calc_cross_arbitrage_spread(67450.0, 67390.0, 2.5, 2.5)
    ns_arb = (time.perf_counter_ns() - t0) / iterations
    print(f"  Cross Arb Net Spread:{ns_arb:6.2f} ns/op ({iterations / (ns_arb * iterations / 1e9):,.0f} ops/sec)")

    # 4. Tick Momentum Streak
    prices = [67000.0 + i * 2.5 for i in range(10)]
    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        _ = calc_tick_momentum(prices)
    ns_mom = (time.perf_counter_ns() - t0) / iterations
    print(f"  Tick Momentum Streak:{ns_mom:6.2f} ns/op ({iterations / (ns_mom * iterations / 1e9):,.0f} ops/sec)")


if __name__ == "__main__":
    print("==================================================================")
    print("      TANGO HFT QUANT ENGINE — HIGH-SPEED BENCHMARK SUITE         ")
    print("==================================================================")
    print(f"Native C++ Core Status: {'LOADED (libfast_hft.so)' if is_native_accelerated() else 'FALLBACK'}")
    benchmark_micro_price()
    benchmark_order_book_imbalance()
    benchmark_json_serialization()
    benchmark_ring_buffer_vwap()
    benchmark_quant_primitives()
    print("==================================================================")
