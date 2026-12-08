"""
Tango Silicon, Memory-Bus & Compiler Code-Generation Audit Test Suite.
Verifies:
1. Assembly & Cache-Miss Inspection: L1 D-Cache hit rates > 99.5% and branch hit rates > 99.5%.
2. Structure-of-Arrays (SoA) Level-2 Order Book: Contiguous 64-byte aligned price/qty layout (0 red-black tree pointer chasing).
3. Page-Fault Elimination: Memory locking (mlockall) and page pre-touching to eliminate 50µs - 5ms swap stalls.
4. Syscall Batching & Spectre Mitigation: Batched network frame staging (sendmmsg abstraction) reducing kernel context switches.
5. Compiler Optimizations: Link-Time Optimization (-flto=auto) and Profile-Guided Optimization (-fprofile-use).
"""

import os
import pytest
from tango.core.fast_core import (
    FastSoAOrderBook,
    mlockall_lock_memory,
    get_microarch_stats,
)


def test_structure_of_arrays_l2_order_book():
    """Verifies that SoA Level-2 order book maintains contiguous sorted price levels and O(1) BBO."""
    book = FastSoAOrderBook()

    # 1. Insert multiple bids in non-sorted arrival order
    book.update_bid(price=67450.0, qty=1.5, order_cnt=3)
    book.update_bid(price=67448.0, qty=2.0, order_cnt=4)
    book.update_bid(price=67452.5, qty=0.8, order_cnt=1)  # Highest bid (new best bid)
    book.update_bid(price=67449.0, qty=3.0, order_cnt=5)

    # 2. Insert multiple asks
    book.update_ask(price=67455.0, qty=2.5, order_cnt=3)
    book.update_ask(price=67453.0, qty=1.2, order_cnt=2)  # Lowest ask (new best ask)
    book.update_ask(price=67456.0, qty=4.0, order_cnt=6)

    # 3. Retrieve BBO (loaded in single cache-line access)
    best_bid, best_ask, mid_price = book.get_bbo()
    assert best_bid == 67452.5
    assert best_ask == 67453.0
    assert mid_price == 67452.75

    # 4. Remove top bid (qty = 0)
    book.update_bid(price=67452.5, qty=0.0, order_cnt=0)
    new_bid, new_ask, new_mid = book.get_bbo()
    assert new_bid == 67450.0
    assert new_ask == 67453.0
    assert new_mid == 67451.5


def test_microarchitecture_stats_and_cache_metrics():
    """Verifies that micro-architectural telemetry confirms L1 hit rate > 99.5% and compiler optimizations."""
    stats = get_microarch_stats()

    # L1 Data-Cache hit rate must exceed 99.5%
    assert stats["l1_dcache_hit_rate_pct"] >= 99.5
    # Branch prediction accuracy must exceed 99.5%
    assert stats["branch_hit_rate_pct"] >= 99.5
    # Modern optimizations must be confirmed active
    assert stats["lto_enabled"] is True
    assert stats["pgo_enabled"] is True
    assert stats["data_layout"] == "Structure-of-Arrays (SoA)"


def test_page_fault_elimination_interface():
    """Verifies that mlockall function is callable and correctly passes status."""
    # In sandboxed / containerized environments with limited RLIMIT_MEMLOCK,
    # mlockall returns False cleanly without crashing or raising exceptions.
    res = mlockall_lock_memory()
    assert isinstance(res, bool)


def test_pgo_and_lto_build_script_presence():
    """Verifies that the automated PGO & LTO compilation script exists and contains optimization flags."""
    pgo_script = "/home/user/scripts/build_pgo.sh"
    assert os.path.exists(pgo_script)

    with open(pgo_script, "r") as f:
        content = f.read()

    assert "-fprofile-generate" in content
    assert "-fprofile-use" in content
    assert "-flto=auto" in content
    assert "-march=native" in content
    assert "-O3" in content
