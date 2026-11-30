"""
High-Performance Native C / C++ Acceleration Interface for Tango HFT.
Prefers native fast_hft C-extension (zero FFI overhead), falling back to libfast_hft.so (ctypes),
and finally to optimized pure-Python math.
"""

from __future__ import annotations
import math
import logging
from typing import List, Tuple

logger = logging.getLogger("tango.fast_core")

_FAST_C_EXT = None
_CTYPES_LIB = None

# Attempt 1: Native Python C-Extension (Zero FFI overhead)
try:
    import fast_hft
    _FAST_C_EXT = fast_hft
    logger.info("[FAST CORE] Using native compiled Python C-extension (fast_hft).")
except ImportError:
    try:
        from tango.core import fast_hft
        _FAST_C_EXT = fast_hft
        logger.info("[FAST CORE] Using native compiled Python C-extension (tango.core.fast_hft).")
    except ImportError:
        _FAST_C_EXT = None

# Attempt 2: C++ ctypes shared library (for ring buffers & stateful structures)
try:
    import ctypes
    from ctypes import c_double, c_int, POINTER, c_void_p, byref
    import os
    import sys

    _CPP_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cpp")
    _CORE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "core")
    _CANDIDATE_DIRS = [_CPP_DIR, _CORE_DIR]

    # Prioritize .so format on all platforms (including Windows via MinGW/ctypes)
    _CANDIDATE_NAMES = [
        "fast_hft.pyd",
        "fast_hft_core.pyd",
        "libfast_hft.dll",
        "fast_hft.dll",
        "fast_hft_core.dll",
        "libfast_hft.so",
        "fast_hft.so",
        "libfast_hft.dylib",
        "fast_hft.dylib",
    ]

    _LIB_PATH = None
    for d in _CANDIDATE_DIRS:
        for name in _CANDIDATE_NAMES:
            candidate = os.path.join(d, name)
            if os.path.exists(candidate):
                _LIB_PATH = candidate
                break
        if _LIB_PATH:
            break

    if _LIB_PATH and os.path.exists(_LIB_PATH):
        _CTYPES_LIB = ctypes.CDLL(_LIB_PATH)

        # Micro-price FFI
        if hasattr(_CTYPES_LIB, "fast_micro_price"):
            _CTYPES_LIB.fast_micro_price.argtypes = [c_double, c_double, c_double, c_double]
            _CTYPES_LIB.fast_micro_price.restype = c_double

        # Order book imbalance FFI
        if hasattr(_CTYPES_LIB, "fast_order_book_imbalance"):
            _CTYPES_LIB.fast_order_book_imbalance.argtypes = [POINTER(c_double), POINTER(c_double), c_int]
            _CTYPES_LIB.fast_order_book_imbalance.restype = c_double

        # Avellaneda-Stoikov FFI
        if hasattr(_CTYPES_LIB, "fast_avellaneda_stoikov"):
            _CTYPES_LIB.fast_avellaneda_stoikov.argtypes = [
                c_double, c_double, c_double, c_double, c_double,
                POINTER(c_double), POINTER(c_double), POINTER(c_double)
            ]
            _CTYPES_LIB.fast_avellaneda_stoikov.restype = None

        # Fast EWMA volatility FFI
        if hasattr(_CTYPES_LIB, "fast_ewma_volatility"):
            _CTYPES_LIB.fast_ewma_volatility.argtypes = [c_double, c_double, c_double]
            _CTYPES_LIB.fast_ewma_volatility.restype = c_double

        # Fast adverse selection check FFI
        if hasattr(_CTYPES_LIB, "fast_adverse_selection_check"):
            _CTYPES_LIB.fast_adverse_selection_check.argtypes = [c_double, c_double, c_double]
            _CTYPES_LIB.fast_adverse_selection_check.restype = c_int

        # Fast cross-arbitrage spread FFI
        if hasattr(_CTYPES_LIB, "fast_cross_arbitrage_spread"):
            _CTYPES_LIB.fast_cross_arbitrage_spread.argtypes = [c_double, c_double, c_double, c_double]
            _CTYPES_LIB.fast_cross_arbitrage_spread.restype = c_double

        # Fast tick momentum FFI
        if hasattr(_CTYPES_LIB, "fast_tick_momentum"):
            _CTYPES_LIB.fast_tick_momentum.argtypes = [POINTER(c_double), c_int, POINTER(c_double), POINTER(c_int)]
            _CTYPES_LIB.fast_tick_momentum.restype = None

        # Token bucket rate-limiter FFI
        if hasattr(_CTYPES_LIB, "fast_token_bucket_acquire"):
            _CTYPES_LIB.fast_token_bucket_acquire.argtypes = [c_int, c_double, c_double, c_double, POINTER(c_double)]
            _CTYPES_LIB.fast_token_bucket_acquire.restype = c_int

        # Ring buffer FFI
        if hasattr(_CTYPES_LIB, "fast_ring_buffer_create"):
            _CTYPES_LIB.fast_ring_buffer_create.argtypes = [c_int]
            _CTYPES_LIB.fast_ring_buffer_create.restype = c_void_p
            _CTYPES_LIB.fast_ring_buffer_free.argtypes = [c_void_p]
            _CTYPES_LIB.fast_ring_buffer_free.restype = None
            _CTYPES_LIB.fast_ring_buffer_push.argtypes = [c_void_p, c_double, c_double]
            _CTYPES_LIB.fast_ring_buffer_push.restype = None
            _CTYPES_LIB.fast_ring_buffer_compute_vwap.argtypes = [c_void_p, POINTER(c_double), POINTER(c_double)]
            _CTYPES_LIB.fast_ring_buffer_compute_vwap.restype = None

        logger.info(f"[FAST CORE] Loaded native acceleration library from: {_LIB_PATH}")
except Exception as e:
    logger.warning(f"[FAST CORE] Could not load ctypes native acceleration library: {e}")
    _CTYPES_LIB = None


def is_native_accelerated() -> bool:
    return _FAST_C_EXT is not None or _CTYPES_LIB is not None


def calc_micro_price(bid_price: float, bid_qty: float, ask_price: float, ask_qty: float) -> float:
    """Calculates queue-weighted micro-price: (Q_bid * P_ask + Q_ask * P_bid) / (Q_bid + Q_ask)"""
    if _FAST_C_EXT is not None:
        return _FAST_C_EXT.micro_price(bid_price, bid_qty, ask_price, ask_qty)
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_micro_price"):
        return float(_CTYPES_LIB.fast_micro_price(bid_price, bid_qty, ask_price, ask_qty))
    total = bid_qty + ask_qty
    if total <= 0:
        return (bid_price + ask_price) * 0.5
    return ((bid_qty * ask_price) + (ask_qty * bid_price)) / total


def calc_order_book_imbalance(bids: List[float], asks: List[float], depth: int = 5) -> float:
    """Calculates OBI across top K depth levels."""
    if _FAST_C_EXT is not None:
        return _FAST_C_EXT.order_book_imbalance(bids, asks, depth)
    k = min(depth, len(bids), len(asks))
    if k <= 0:
        return 0.0
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_order_book_imbalance"):
        arr_b = (ctypes.c_double * k)(*bids[:k])
        arr_a = (ctypes.c_double * k)(*asks[:k])
        return float(_CTYPES_LIB.fast_order_book_imbalance(arr_b, arr_a, k))
    bid_sum = sum(bids[:k])
    ask_sum = sum(asks[:k])
    total = bid_sum + ask_sum
    if total <= 0:
        return 0.0
    return (bid_sum - ask_sum) / total


def calc_avellaneda_stoikov(
    mid_price: float,
    inventory: float,
    gamma: float,
    sigma_sq: float,
    half_spread: float
) -> Tuple[float, float, float]:
    """Computes (optimal_bid, optimal_ask, reservation_price) with C-acceleration."""
    if _FAST_C_EXT is not None:
        return _FAST_C_EXT.avellaneda_stoikov(mid_price, inventory, gamma, sigma_sq, half_spread)
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_avellaneda_stoikov"):
        bid = ctypes.c_double(0.0)
        ask = ctypes.c_double(0.0)
        res = ctypes.c_double(0.0)
        _CTYPES_LIB.fast_avellaneda_stoikov(
            mid_price, inventory, gamma, sigma_sq, half_spread,
            ctypes.byref(bid), ctypes.byref(ask), ctypes.byref(res)
        )
        return bid.value, ask.value, res.value
    reservation = mid_price - (inventory * gamma * sigma_sq)
    return reservation - half_spread, reservation + half_spread, reservation


def calc_ewma_volatility(prev_variance: float, return_sq: float, decay_lambda: float = 0.94) -> float:
    """Calculates rolling EWMA variance for dynamic spread adaptation (~1ns)."""
    if _FAST_C_EXT is not None and hasattr(_FAST_C_EXT, "ewma_volatility"):
        return float(_FAST_C_EXT.ewma_volatility(prev_variance, return_sq, decay_lambda))
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_ewma_volatility"):
        return float(_CTYPES_LIB.fast_ewma_volatility(prev_variance, return_sq, decay_lambda))
    return (decay_lambda * prev_variance) + ((1.0 - decay_lambda) * return_sq)


def check_adverse_selection(micro_price: float, mid_price: float, threshold_bps: float = 3.0) -> bool:
    """Checks whether micro-price skew indicates toxic taker flow sweeping the book."""
    if _FAST_C_EXT is not None and hasattr(_FAST_C_EXT, "adverse_selection_check"):
        return bool(_FAST_C_EXT.adverse_selection_check(micro_price, mid_price, threshold_bps))
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_adverse_selection_check"):
        return bool(_CTYPES_LIB.fast_adverse_selection_check(micro_price, mid_price, threshold_bps))
    if mid_price <= 0.0:
        return False
    diff_bps = (abs(micro_price - mid_price) / mid_price) * 10000.0
    return diff_bps >= threshold_bps


def calc_cross_arbitrage_spread(bid_b: float, ask_a: float, fee_a_bps: float = 2.5, fee_b_bps: float = 2.5) -> float:
    """Computes net cross-exchange arbitrage spread in bps after trading fees."""
    if _FAST_C_EXT is not None and hasattr(_FAST_C_EXT, "cross_arbitrage_spread"):
        return float(_FAST_C_EXT.cross_arbitrage_spread(bid_b, ask_a, fee_a_bps, fee_b_bps))
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_cross_arbitrage_spread"):
        return float(_CTYPES_LIB.fast_cross_arbitrage_spread(bid_b, ask_a, fee_a_bps, fee_b_bps))
    if ask_a <= 0.0:
        return -9999.0
    gross_bps = ((bid_b - ask_a) / ask_a) * 10000.0
    return gross_bps - (fee_a_bps + fee_b_bps)


def calc_tick_momentum(prices: List[float]) -> Tuple[float, int]:
    """Evaluates instantaneous velocity in bps and consecutive directional streak."""
    if not prices or len(prices) < 2:
        return 0.0, 0
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_tick_momentum"):
        k = len(prices)
        arr = (ctypes.c_double * k)(*prices)
        out_mom = ctypes.c_double(0.0)
        out_streak = ctypes.c_int(0)
        _CTYPES_LIB.fast_tick_momentum(arr, k, ctypes.byref(out_mom), ctypes.byref(out_streak))
        return out_mom.value, out_streak.value
    p_first = prices[0]
    p_last = prices[-1]
    mom_bps = ((p_last - p_first) / p_first) * 10000.0 if p_first > 0 else 0.0
    streak = 0
    if mom_bps > 0:
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] >= prices[i - 1]:
                streak += 1
            else:
                break
    elif mom_bps < 0:
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] <= prices[i - 1]:
                streak += 1
            else:
                break
    return mom_bps, streak


class FastNativeRingBuffer:
    """Fast cache-aligned rolling VWAP and StDev buffer backed by C++."""
    def __init__(self, capacity: int = 60):
        self.capacity = capacity
        self._handle = None
        if _CTYPES_LIB is not None:
            self._handle = _CTYPES_LIB.fast_ring_buffer_create(ctypes.c_int(capacity))
        self._py_prices: List[float] = []
        self._py_volumes: List[float] = []

    def push(self, price: float, volume: float) -> None:
        if self._handle is not None and _CTYPES_LIB is not None:
            _CTYPES_LIB.fast_ring_buffer_push(self._handle, ctypes.c_double(price), ctypes.c_double(volume))
        else:
            self._py_prices.append(price)
            self._py_volumes.append(volume)
            if len(self._py_prices) > self.capacity:
                self._py_prices.pop(0)
                self._py_volumes.pop(0)

    def compute_vwap(self) -> Tuple[float, float]:
        """Returns (vwap, stdev)."""
        if self._handle is not None and _CTYPES_LIB is not None:
            vwap = ctypes.c_double(0.0)
            stdev = ctypes.c_double(0.0)
            _CTYPES_LIB.fast_ring_buffer_compute_vwap(self._handle, ctypes.byref(vwap), ctypes.byref(stdev))
            return vwap.value, stdev.value

        if not self._py_volumes or sum(self._py_volumes) <= 0:
            return 0.0, 0.0

        cum_pv = sum(p * v for p, v in zip(self._py_prices, self._py_volumes))
        cum_v = sum(self._py_volumes)
        vwap = cum_pv / cum_v

        variance = sum((p - vwap) ** 2 for p in self._py_prices) / len(self._py_prices)
        stdev = math.sqrt(variance)
        return vwap, stdev

    def __del__(self):
        try:
            handle = getattr(self, "_handle", None)
            lib = _CTYPES_LIB
            if handle is not None and lib is not None:
                free_fn = getattr(lib, "fast_ring_buffer_free", None)
                if free_fn is not None:
                    free_fn(handle)
        except Exception:
            pass
        self._handle = None


# =========================================================================
# C++ High-Frequency System Diagnostics & Telemetry
# =========================================================================

def fast_monotonic_nanos() -> int:
    """Returns 64-bit nanosecond monotonic timestamp via C++ or time.monotonic_ns()."""
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_monotonic_nanos"):
        _CTYPES_LIB.fast_monotonic_nanos.restype = ctypes.c_uint64
        return int(_CTYPES_LIB.fast_monotonic_nanos())
    return time.monotonic_ns()


def fast_get_process_memory_mb(pid: int = 0) -> Tuple[float, float]:
    """Returns (rss_mb, vsz_mb) for given process (0 = current process) via C++."""
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_get_process_memory_kb"):
        rss = ctypes.c_uint64()
        vsz = ctypes.c_uint64()
        _CTYPES_LIB.fast_get_process_memory_kb.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint64)]
        if _CTYPES_LIB.fast_get_process_memory_kb(pid, ctypes.byref(rss), ctypes.byref(vsz)):
            return round(rss.value / 1024.0, 2), round(vsz.value / 1024.0, 2)

    # Fallback to /proc/self/statm
    try:
        with open("/proc/self/statm" if pid <= 0 else f"/proc/{pid}/statm", "r") as f:
            parts = f.read().split()
            vsz_pages, rss_pages = int(parts[0]), int(parts[1])
            return round(rss_pages * 4 / 1024.0, 2), round(vsz_pages * 4 / 1024.0, 2)
    except Exception:
        return 0.0, 0.0


def fast_get_system_memory_mb() -> Tuple[float, float, float]:
    """Returns (total_mb, available_mb, cached_mb) for system RAM via C++."""
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_get_system_memory_kb"):
        total = ctypes.c_uint64()
        avail = ctypes.c_uint64()
        cached = ctypes.c_uint64()
        _CTYPES_LIB.fast_get_system_memory_kb.argtypes = [
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
        ]
        if _CTYPES_LIB.fast_get_system_memory_kb(ctypes.byref(total), ctypes.byref(avail), ctypes.byref(cached)):
            return round(total.value / 1024.0, 2), round(avail.value / 1024.0, 2), round(cached.value / 1024.0, 2)

    try:
        with open("/proc/meminfo", "r") as f:
            tot, avail, cached, buffers = 0, 0, 0, 0
            for line in f:
                if line.startswith("MemTotal:"):
                    tot = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail = int(line.split()[1])
                elif line.startswith("Cached:"):
                    cached = int(line.split()[1])
                elif line.startswith("Buffers:"):
                    buffers = int(line.split()[1])
            return round(tot / 1024.0, 2), round(avail / 1024.0, 2), round((cached + buffers) / 1024.0, 2)
    except Exception:
        return 0.0, 0.0, 0.0


def fast_get_network_bandwidth_bytes(interface: str = "all") -> Tuple[int, int]:
    """Returns (rx_bytes, tx_bytes) via C++ procfs parser."""
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_get_network_bandwidth"):
        rx = ctypes.c_uint64()
        tx = ctypes.c_uint64()
        _CTYPES_LIB.fast_get_network_bandwidth.argtypes = [
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
        ]
        b_iface = interface.encode("utf-8")
        if _CTYPES_LIB.fast_get_network_bandwidth(b_iface, ctypes.byref(rx), ctypes.byref(tx)):
            return int(rx.value), int(tx.value)
    return 0, 0


def fast_trim_process_heap() -> bool:
    """Invokes glibc malloc_trim(0) to release unused heap memory back to the operating system."""
    if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_trim_process_heap"):
        return bool(_CTYPES_LIB.fast_trim_process_heap())
    try:
        libc = ctypes.CDLL(None)
        if hasattr(libc, "malloc_trim"):
            return bool(libc.malloc_trim(0))
    except Exception:
        pass
    return False


class FastLatencyTracker:
    """Rolling C++ microsecond latency tracker and profiler."""

    def __init__(self, capacity: int = 1000):
        self.capacity = capacity
        self._handle = None
        if _CTYPES_LIB is not None and hasattr(_CTYPES_LIB, "fast_latency_tracker_create"):
            _CTYPES_LIB.fast_latency_tracker_create.restype = ctypes.c_void_p
            self._handle = _CTYPES_LIB.fast_latency_tracker_create(ctypes.c_int(capacity))
        self._py_samples: List[float] = []

    def record(self, latency_micros: float) -> None:
        if self._handle is not None and _CTYPES_LIB is not None:
            _CTYPES_LIB.fast_latency_tracker_record.argtypes = [ctypes.c_void_p, ctypes.c_double]
            _CTYPES_LIB.fast_latency_tracker_record(self._handle, ctypes.c_double(latency_micros))
        else:
            self._py_samples.append(latency_micros)
            if len(self._py_samples) > self.capacity:
                self._py_samples.pop(0)

    def stats(self) -> Dict[str, float]:
        if self._handle is not None and _CTYPES_LIB is not None:
            min_v = ctypes.c_double()
            max_v = ctypes.c_double()
            mean_v = ctypes.c_double()
            p99_v = ctypes.c_double()
            _CTYPES_LIB.fast_latency_tracker_stats.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
            ]
            _CTYPES_LIB.fast_latency_tracker_stats(
                self._handle,
                ctypes.byref(min_v),
                ctypes.byref(max_v),
                ctypes.byref(mean_v),
                ctypes.byref(p99_v),
            )
            return {
                "min_us": round(min_v.value, 2),
                "max_us": round(max_v.value, 2),
                "mean_us": round(mean_v.value, 2),
                "p99_us": round(p99_v.value, 2),
            }

        if not self._py_samples:
            return {"min_us": 0.0, "max_us": 0.0, "mean_us": 0.0, "p99_us": 0.0}

        s = sorted(self._py_samples)
        p99_idx = int(len(s) * 0.99)
        if p99_idx >= len(s):
            p99_idx = len(s) - 1
        return {
            "min_us": round(s[0], 2),
            "max_us": round(s[-1], 2),
            "mean_us": round(sum(s) / len(s), 2),
            "p99_us": round(s[p99_idx], 2),
        }

    def __del__(self):
        try:
            handle = getattr(self, "_handle", None)
            lib = _CTYPES_LIB
            if handle is not None and lib is not None:
                free_fn = getattr(lib, "fast_latency_tracker_free", None)
                if free_fn is not None:
                    free_fn.argtypes = [ctypes.c_void_p]
                    free_fn(handle)
        except Exception:
            pass
        self._handle = None

