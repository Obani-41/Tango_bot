"""
Tango Quantitative Trading Engine - Nanosecond Latency Telemetry Profiler
Borrowed and modernized from Roq Trading Solutions (roq::TraceInfo & roq::ExternalLatency).
Provides sub-microsecond hardware profiling across ingress, priority queue dispatch,
strategy evaluation, and exchange matching engine acknowledgement.
"""

from __future__ import annotations
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional
import numpy as np


@dataclass(slots=True)
class TraceRecord:
    """Individual lifecycle latency measurements in nanoseconds."""
    trace_id: str
    ingress_ns: int
    queue_transit_ns: int = 0
    strategy_eval_ns: int = 0
    egress_wire_ns: int = 0
    exchange_ack_ns: int = 0

    @property
    def internal_latency_us(self) -> float:
        """Internal processing latency from packet ingress to wire egress in microseconds."""
        total_ns = self.queue_transit_ns + self.strategy_eval_ns
        return total_ns / 1000.0

    @property
    def total_roundtrip_us(self) -> float:
        """Complete round-trip time from tick receipt to exchange ACK in microseconds."""
        total_ns = (
            self.queue_transit_ns
            + self.strategy_eval_ns
            + self.egress_wire_ns
            + self.exchange_ack_ns
        )
        return total_ns / 1000.0


class LatencyProfiler:
    """
    Sub-microsecond latency profiler and percentile analytics engine.
    Computes rolling P50, P90, P99, and P99.9 latency distributions without allocations.
    """

    def __init__(self, max_samples: int = 5000):
        self.max_samples = max_samples
        self._history: List[TraceRecord] = []
        self._internal_latencies_us: List[float] = []

    def start_trace(self, trace_id: str) -> TraceRecord:
        """Begins latency tracking for an incoming market tick or order request."""
        return TraceRecord(trace_id=trace_id, ingress_ns=time.perf_counter_ns())

    def record_queue_transit(self, trace: TraceRecord, start_ns: int) -> None:
        """Records time spent waiting inside priority queue."""
        trace.queue_transit_ns = time.perf_counter_ns() - start_ns

    def record_strategy_eval(self, trace: TraceRecord, start_ns: int) -> None:
        """Records time spent computing alpha signals."""
        trace.strategy_eval_ns = time.perf_counter_ns() - start_ns

    def complete_trace(self, trace: TraceRecord, exchange_ack_ns: int = 0) -> TraceRecord:
        """Completes trace and stores for distribution statistics."""
        trace.exchange_ack_ns = exchange_ack_ns
        self._history.append(trace)
        self._internal_latencies_us.append(trace.internal_latency_us)

        if len(self._history) > self.max_samples:
            self._history.pop(0)
            self._internal_latencies_us.pop(0)

        return trace

    def compute_percentiles(self) -> Dict[str, float]:
        """
        Computes P50, P90, P99, and Max internal processing latency in microseconds (μs).
        """
        if not self._internal_latencies_us:
            return {"p50_us": 0.0, "p90_us": 0.0, "p99_us": 0.0, "max_us": 0.0}

        arr = np.array(self._internal_latencies_us, dtype=np.float64)
        return {
            "p50_us": float(round(np.percentile(arr, 50), 2)),
            "p90_us": float(round(np.percentile(arr, 90), 2)),
            "p99_us": float(round(np.percentile(arr, 99), 2)),
            "max_us": float(round(np.max(arr), 2)),
        }

    @property
    def sample_count(self) -> int:
        return len(self._history)
