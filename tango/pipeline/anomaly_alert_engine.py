"""
Tango Automated Anomaly & Drift Alerting Rules Engine.
Monitors operational microstructure degradation in real time before monetary losses occur:
1. WIRE_LATENCY_DEGRADED: p99 exchange-to-NIC latency > 2x 7-day baseline.
2. FILL_SLIPPAGE_DRIFT: Realized taker slippage > 1.5x modeled slippage over last 50 trades.
3. BOOK_RESYNC_STORM: More than 3 Level-2 order book snapshot resyncs within 60 seconds.
4. PYTHON_LOOP_JITTER: Python strategy callback p99 exceeds 500 µs (0.50 ms).
"""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger("tango.alert_engine")


class AlertSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertRuleId(str, Enum):
    WIRE_LATENCY_DEGRADED = "WIRE_LATENCY_DEGRADED"
    FILL_SLIPPAGE_DRIFT = "FILL_SLIPPAGE_DRIFT"
    BOOK_RESYNC_STORM = "BOOK_RESYNC_STORM"
    PYTHON_LOOP_JITTER = "PYTHON_LOOP_JITTER"


@dataclass
class AnomalyAlert:
    alert_id: str
    rule_id: AlertRuleId
    severity: AlertSeverity
    title: str
    message: str
    current_value: float
    threshold_value: float
    baseline_value: float
    ratio: float
    unit: str
    timestamp_ns: int
    timestamp_iso: str
    runbook_guard_id: str
    recommended_action: str
    is_active: bool = True


class AutomatedAnomalyAlertEngine:
    """Evaluates high-reliability operational telemetry against anomaly alerting rules."""

    def __init__(self):
        # Baselines
        self.baseline_wire_latency_ms: float = 8.5       # 7-day baseline: 8.5 ms
        self.baseline_modeled_slippage_bps: float = 1.2   # Modeled slippage: 1.2 bps
        self.resync_storm_max_count: int = 3             # Max 3 resyncs in 60s
        self.python_jitter_threshold_us: float = 500.0   # p99 > 500 µs

        # Rolling telemetry buffers
        self.recent_wire_latencies_ms: deque = deque(maxlen=200)
        self.recent_realized_slippages_bps: deque = deque(maxlen=50)
        self.resync_event_timestamps: deque = deque(maxlen=20)
        self.recent_python_callback_latencies_us: deque = deque(maxlen=200)

        # Active & historical alerts
        self.active_alerts: Dict[str, AnomalyAlert] = {}
        self.alert_history: List[AnomalyAlert] = []

        # Seed nominal operational baseline telemetry
        for _ in range(50):
            self.recent_wire_latencies_ms.append(8.2)
            self.recent_realized_slippages_bps.append(1.1)
            self.recent_python_callback_latencies_us.append(85.0)

    def record_wire_latency(self, latency_ms: float):
        """Records an exchange-to-NIC one-way or round-trip packet latency."""
        self.recent_wire_latencies_ms.append(latency_ms)

    def record_trade_slippage(self, realized_slippage_bps: float):
        """Records realized execution slippage on a taker order."""
        self.recent_realized_slippages_bps.append(realized_slippage_bps)

    def record_book_resync(self, timestamp: Optional[float] = None):
        """Records an L2 order book snapshot resynchronization event."""
        self.resync_event_timestamps.append(timestamp or time.time())

    def record_python_callback_latency(self, latency_us: float):
        """Records strategy Python callback loop latency in microseconds."""
        self.recent_python_callback_latencies_us.append(latency_us)

    def evaluate_rules(self) -> List[AnomalyAlert]:
        """Evaluates all 4 alerting rules against current sliding telemetry windows."""
        now = time.time()
        now_ns = int(now * 1e9)
        now_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now))
        newly_fired: List[AnomalyAlert] = []

        # -------------------------------------------------------------
        # RULE 1: WIRE_LATENCY_DEGRADED (p99 wire latency > 2x baseline)
        # -------------------------------------------------------------
        if len(self.recent_wire_latencies_ms) >= 10:
            sorted_lat = sorted(self.recent_wire_latencies_ms)
            p99_idx = int(len(sorted_lat) * 0.99)
            p99_wire = sorted_lat[min(p99_idx, len(sorted_lat) - 1)]
            wire_threshold = self.baseline_wire_latency_ms * 2.0  # 17.0 ms

            if p99_wire > wire_threshold:
                ratio = p99_wire / self.baseline_wire_latency_ms
                alert = AnomalyAlert(
                    alert_id=f"alert_wire_{now_ns}",
                    rule_id=AlertRuleId.WIRE_LATENCY_DEGRADED,
                    severity=AlertSeverity.WARNING,
                    title="Degraded Exchange Wire Latency Detected",
                    message=f"Exchange-to-NIC p99 wire latency ({p99_wire:.2f} ms) exceeds 2x baseline ({wire_threshold:.2f} ms). Ratio: {ratio:.2f}x.",
                    current_value=round(p99_wire, 2),
                    threshold_value=round(wire_threshold, 2),
                    baseline_value=round(self.baseline_wire_latency_ms, 2),
                    ratio=round(ratio, 2),
                    unit="ms",
                    timestamp_ns=now_ns,
                    timestamp_iso=now_iso,
                    runbook_guard_id="NETWORK_JITTER",
                    recommended_action="Inspect colocation switch interface, verify solarflare kernel bypass, or fail over to secondary BGP route.",
                )
                self.active_alerts[AlertRuleId.WIRE_LATENCY_DEGRADED.value] = alert
                newly_fired.append(alert)
            else:
                self.active_alerts.pop(AlertRuleId.WIRE_LATENCY_DEGRADED.value, None)

        # -------------------------------------------------------------
        # RULE 2: FILL_SLIPPAGE_DRIFT (realized > 1.5x modeled over 50 trades)
        # -------------------------------------------------------------
        if len(self.recent_realized_slippages_bps) >= 10:
            avg_slippage = sum(self.recent_realized_slippages_bps) / len(self.recent_realized_slippages_bps)
            slip_threshold = self.baseline_modeled_slippage_bps * 1.5  # 1.80 bps

            if avg_slippage > slip_threshold:
                ratio = avg_slippage / self.baseline_modeled_slippage_bps
                alert = AnomalyAlert(
                    alert_id=f"alert_slip_{now_ns}",
                    rule_id=AlertRuleId.FILL_SLIPPAGE_DRIFT,
                    severity=AlertSeverity.CRITICAL,
                    title="Realized Taker Slippage Drift Detected",
                    message=f"Realized taker slippage ({avg_slippage:.2f} bps) exceeds 1.5x modeled slippage ({slip_threshold:.2f} bps). Ratio: {ratio:.2f}x.",
                    current_value=round(avg_slippage, 2),
                    threshold_value=round(slip_threshold, 2),
                    baseline_value=round(self.baseline_modeled_slippage_bps, 2),
                    ratio=round(ratio, 2),
                    unit="bps",
                    timestamp_ns=now_ns,
                    timestamp_iso=now_iso,
                    runbook_guard_id="SLIPPAGE_EXCESS",
                    recommended_action="Widen passive quote offsets or throttle aggressive IOC taker sweeps until liquidity deepens.",
                )
                self.active_alerts[AlertRuleId.FILL_SLIPPAGE_DRIFT.value] = alert
                newly_fired.append(alert)
            else:
                self.active_alerts.pop(AlertRuleId.FILL_SLIPPAGE_DRIFT.value, None)

        # -------------------------------------------------------------
        # RULE 3: BOOK_RESYNC_STORM (> 3 L2 resyncs within 60 seconds)
        # -------------------------------------------------------------
        cutoff_60s = now - 60.0
        recent_resyncs = [t for t in self.resync_event_timestamps if t >= cutoff_60s]
        resync_count = len(recent_resyncs)

        if resync_count > self.resync_storm_max_count:
            alert = AnomalyAlert(
                alert_id=f"alert_resync_{now_ns}",
                rule_id=AlertRuleId.BOOK_RESYNC_STORM,
                severity=AlertSeverity.CRITICAL,
                title="Level-2 Order Book Resynchronization Storm",
                message=f"Detected {resync_count} order book snapshot resyncs in the last 60 seconds (Limit: {self.resync_storm_max_count}).",
                current_value=float(resync_count),
                threshold_value=float(self.resync_storm_max_count),
                baseline_value=0.0,
                ratio=round(resync_count / max(1, self.resync_storm_max_count), 2),
                unit="resyncs/60s",
                timestamp_ns=now_ns,
                timestamp_iso=now_iso,
                runbook_guard_id="FEED_GAP",
                recommended_action="Cancel resting quotes immediately. Re-establish websocket connection to secondary feed arbitrator.",
            )
            self.active_alerts[AlertRuleId.BOOK_RESYNC_STORM.value] = alert
            newly_fired.append(alert)
        else:
            self.active_alerts.pop(AlertRuleId.BOOK_RESYNC_STORM.value, None)

        # -------------------------------------------------------------
        # RULE 4: PYTHON_LOOP_JITTER (p99 callback latency > 500 µs)
        # -------------------------------------------------------------
        if len(self.recent_python_callback_latencies_us) >= 10:
            sorted_py = sorted(self.recent_python_callback_latencies_us)
            p99_idx = int(len(sorted_py) * 0.99)
            p99_py = sorted_py[min(p99_idx, len(sorted_py) - 1)]

            if p99_py > self.python_jitter_threshold_us:
                ratio = p99_py / self.python_jitter_threshold_us
                alert = AnomalyAlert(
                    alert_id=f"alert_jitter_{now_ns}",
                    rule_id=AlertRuleId.PYTHON_LOOP_JITTER,
                    severity=AlertSeverity.WARNING,
                    title="Python Strategy Callback Loop Jitter Detected",
                    message=f"Python callback loop p99 ({p99_py:.1f} µs) exceeds 500 µs threshold. Ratio: {ratio:.2f}x.",
                    current_value=round(p99_py, 1),
                    threshold_value=round(self.python_jitter_threshold_us, 1),
                    baseline_value=85.0,
                    ratio=round(ratio, 2),
                    unit="µs",
                    timestamp_ns=now_ns,
                    timestamp_iso=now_iso,
                    runbook_guard_id="THREAD_HANG",
                    recommended_action="Isolate Python strategy process to pinned CPU core, trigger mimalloc purge, or engage C++ fast-path bypass.",
                )
                self.active_alerts[AlertRuleId.PYTHON_LOOP_JITTER.value] = alert
                newly_fired.append(alert)
            else:
                self.active_alerts.pop(AlertRuleId.PYTHON_LOOP_JITTER.value, None)

        # Append to historical audit
        for a in newly_fired:
            self.alert_history.append(a)

        return newly_fired

    def get_status(self) -> Dict[str, Any]:
        """Returns comprehensive alerting rules status and telemetry."""
        # Calculate current telemetry metrics
        sorted_lat = sorted(self.recent_wire_latencies_ms) if self.recent_wire_latencies_ms else [0.0]
        p99_wire = sorted_lat[int(len(sorted_lat) * 0.99)] if sorted_lat else 0.0

        avg_slip = (sum(self.recent_realized_slippages_bps) / len(self.recent_realized_slippages_bps)) if self.recent_realized_slippages_bps else 0.0

        cutoff_60s = time.time() - 60.0
        resync_count = len([t for t in self.resync_event_timestamps if t >= cutoff_60s])

        sorted_py = sorted(self.recent_python_callback_latencies_us) if self.recent_python_callback_latencies_us else [0.0]
        p99_py = sorted_py[int(len(sorted_py) * 0.99)] if sorted_py else 0.0

        return {
            "active_alert_count": len(self.active_alerts),
            "active_alerts": [asdict(a) for a in self.active_alerts.values()],
            "rules": [
                {
                    "rule_id": AlertRuleId.WIRE_LATENCY_DEGRADED.value,
                    "name": "Wire Latency Degradation",
                    "baseline": f"{self.baseline_wire_latency_ms:.1f} ms",
                    "threshold": f"{self.baseline_wire_latency_ms * 2.0:.1f} ms (2x baseline)",
                    "current": f"{p99_wire:.2f} ms",
                    "is_tripped": AlertRuleId.WIRE_LATENCY_DEGRADED.value in self.active_alerts,
                },
                {
                    "rule_id": AlertRuleId.FILL_SLIPPAGE_DRIFT.value,
                    "name": "Taker Slippage Drift",
                    "baseline": f"{self.baseline_modeled_slippage_bps:.2f} bps",
                    "threshold": f"{self.baseline_modeled_slippage_bps * 1.5:.2f} bps (1.5x modeled)",
                    "current": f"{avg_slip:.2f} bps",
                    "is_tripped": AlertRuleId.FILL_SLIPPAGE_DRIFT.value in self.active_alerts,
                },
                {
                    "rule_id": AlertRuleId.BOOK_RESYNC_STORM.value,
                    "name": "L2 Book Resync Storm",
                    "baseline": "0 resyncs/60s",
                    "threshold": f"> {self.resync_storm_max_count} resyncs/60s",
                    "current": f"{resync_count} resyncs/60s",
                    "is_tripped": AlertRuleId.BOOK_RESYNC_STORM.value in self.active_alerts,
                },
                {
                    "rule_id": AlertRuleId.PYTHON_LOOP_JITTER.value,
                    "name": "Python Callback Loop Jitter",
                    "baseline": "85.0 µs",
                    "threshold": f"{self.python_jitter_threshold_us:.1f} µs",
                    "current": f"{p99_py:.1f} µs",
                    "is_tripped": AlertRuleId.PYTHON_LOOP_JITTER.value in self.active_alerts,
                },
            ],
        }


# Global singleton instance
anomaly_alert_engine = AutomatedAnomalyAlertEngine()
