#!/usr/bin/env python3
"""
TANGO HFT QUANT ENGINE — HIGH-PERFORMANCE WATCHDOG & SELF-HEALING SUPERVISOR
=============================================================================
Continuously supervises all background trading engine processes, integrates
with the High-Performance Structured Logging System, executes C++ hardware
and ProcFS telemetry inspection, and invokes automated Google/Netflix/RenTech-grade
remediation shell scripts to resolve:
  - Cache capacities & SQLite WAL bloat
  - Process memory leaks & glibc heap compaction
  - Network bandwidth saturation & TCP socket degradation
  - Process collisions, deadlocks, and latency bottlenecks
=============================================================================
"""

import argparse
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from tango.paths import DEFAULT_DB_PATH as PATH_DB, WATCHDOG_LOG, WATCHDOG_PID, WATCHDOG_STATE
from tango.ops.remediation import (
    execute_cache_remediation,
    execute_conflict_remediation,
    execute_memory_remediation,
    execute_network_remediation,
    execute_shell_health_check,
    perform_wal_checkpoint,
    restart_server,
)

from tango.core.fast_core import (
    FastLatencyTracker,
    fast_get_network_bandwidth_bytes,
    fast_get_process_memory_mb,
    fast_get_system_memory_mb,
    fast_monotonic_nanos,
    fast_trim_process_heap,
)
from tango.core.logging_system import LogCategory, LogLevel, get_logger

LOG_FILE = str(WATCHDOG_LOG)
STATE_FILE = str(WATCHDOG_STATE)
DB_PATH = str(PATH_DB)


def log_msg(level: str, message: str, category: str = "SYSTEM"):
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{now_str}] [{level:5s}] [{category:8s}] {message}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

    # Forward to structured logging system
    logger = get_logger()
    lvl = LogLevel.INFO
    if level in ("WARN", "WARNING"):
        lvl = LogLevel.WARN
    elif level in ("ERROR", "ALERT"):
        lvl = LogLevel.ERROR
    elif level == "CRITICAL":
        lvl = LogLevel.CRITICAL

    cat = LogCategory.SYSTEM
    if hasattr(LogCategory, category):
        cat = getattr(LogCategory, category)

    logger.log(lvl, cat, "WatchdogSupervisor", message)


def record_incident_in_db(incident_type: str, severity: str, details: str, action_taken: str):
    """Records diagnostic incidents into SQLite for institutional auditability."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchdog_incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    details TEXT NOT NULL,
                    action_taken TEXT NOT NULL,
                    resolved INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
            """
            )
            conn.execute(
                "INSERT INTO watchdog_incidents (incident_type, severity, details, action_taken, created_at) VALUES (?, ?, ?, ?, ?)",
                (incident_type, severity, details, action_taken, datetime.now(timezone.utc).isoformat()),
            )
        conn.close()
    except Exception as e:
        log_msg("WARN", f"Could not record incident in DB: {e}", category="FAILURE")


# Remediation helpers are imported from tango.ops.remediation (cross-platform).


# ==============================================================================
# Watchdog Supervisor Class
# ==============================================================================


class WatchdogSupervisor:
    def __init__(self, port: int = 8000, check_interval: float = 3.0):
        self.port = port
        self.interval = check_interval
        self.running = False
        self.total_checks = 0
        self.total_errors = 0
        self.auto_restarts = 0
        self.remediations_executed = 0
        self.consecutive_healthy = 0
        self.consecutive_failures = 0
        self.last_check_result = {}
        self.start_time = time.time()
        self.last_nanos_polled = fast_monotonic_nanos()
        self.latency_tracker = FastLatencyTracker(500)
        self.logger = get_logger()

        # Telemetry history for rate calculation
        self._last_rx_bytes = 0
        self._last_tx_bytes = 0
        self._last_bw_time = time.time()
        rx, tx = fast_get_network_bandwidth_bytes("all")
        self._last_rx_bytes = rx
        self._last_tx_bytes = tx

    def audit_resources_and_telemetry(self) -> Dict[str, Any]:
        """Gathers sub-microsecond C++ hardware, memory, cache, and bandwidth metrics."""
        now = time.time()
        dt = max(now - self._last_bw_time, 0.001)

        # 1. System Memory & Process Memory (C++ ProcFS inspect)
        tot_mb, avail_mb, cached_mb = fast_get_system_memory_mb()
        server_pid = self.last_check_result.get("pid", "")
        pid_int = int(server_pid) if server_pid and server_pid.isdigit() else 0
        rss_mb, vsz_mb = fast_get_process_memory_mb(pid_int)

        # 2. Network Bandwidth (C++ ProcFS inspect)
        rx_b, tx_b = fast_get_network_bandwidth_bytes("all")
        rx_rate_kbps = round(((rx_b - self._last_rx_bytes) / 1024.0) / dt, 2)
        tx_rate_kbps = round(((tx_b - self._last_tx_bytes) / 1024.0) / dt, 2)
        self._last_rx_bytes = rx_b
        self._last_tx_bytes = tx_b
        self._last_bw_time = now

        # 3. Cache Capacities
        wal_path = f"{DB_PATH}-wal"
        wal_kb = 0
        if os.path.exists(wal_path):
            try:
                wal_kb = os.path.getsize(wal_path) // 1024
            except Exception:
                pass

        return {
            "server_pid": pid_int,
            "server_rss_mb": rss_mb,
            "server_vsz_mb": vsz_mb,
            "system_ram_total_mb": tot_mb,
            "system_ram_available_mb": avail_mb,
            "system_ram_cached_mb": cached_mb,
            "sqlite_wal_kb": wal_kb,
            "network_rx_rate_kbps": rx_rate_kbps,
            "network_tx_rate_kbps": tx_rate_kbps,
        }

    def inspect_logging_anomalies(self) -> List[Dict[str, Any]]:
        """Extracts structured logging anomalies emitted by engine components."""
        curr_nanos = fast_monotonic_nanos()
        anomalies = self.logger.get_recent_anomalies(since_nanos=self.last_nanos_polled)
        self.last_nanos_polled = curr_nanos

        for a in anomalies:
            cat = a.get("category", "")
            comp = a.get("component", "")
            msg = a.get("message", "")
            lat = a.get("latency_us")

            if lat is not None:
                self.latency_tracker.record(float(lat))

            # Record critical failures into database
            if a.get("level") in ("ERROR", "CRITICAL") or cat == "FAILURE":
                record_incident_in_db(f"{cat}_{comp.upper()}", a.get("level", "ERROR"), msg, "Logged & monitored by supervisor")

        return anomalies

    def run_single_audit(self) -> dict:
        """Executes full diagnostic loop, analyzes logs, and triggers automated remediation."""
        result = execute_shell_health_check(port=self.port)
        self.total_checks += 1
        self.last_check_result = result

        if result.get("exit_code") == 0:
            self.consecutive_healthy += 1
            self.consecutive_failures = 0
        else:
            self.consecutive_healthy = 0
            self.consecutive_failures += 1
            self.total_errors += 1

        # C++ Resource Metrics
        resources = self.audit_resources_and_telemetry()

        # Logging System Anomalies
        anomalies = self.inspect_logging_anomalies()

        # -------------------------------------------------------------
        # Automated Remediation Decision Matrix
        # -------------------------------------------------------------

        # Rule 1: Cache Bloat Remediation
        if resources["sqlite_wal_kb"] > 16384 or "WAL file elevated" in result.get("details", ""):
            execute_cache_remediation()
            self.remediations_executed += 1

        # Rule 2: Memory Leak / RAM Pressure Remediation
        if resources["server_rss_mb"] > 500:
            execute_memory_remediation(port=self.port, ceiling_mb=650)
            self.remediations_executed += 1

        # Rule 3: Process Collision Remediation
        if "Multiple processes" in result.get("details", "") or result.get("errors_count", 0) > 1:
            execute_conflict_remediation(port=self.port)
            self.remediations_executed += 1

        # Rule 4: Server Unresponsive Crash Remediation
        if result.get("exit_code") == 2:
            log_msg("WARN", f"[SUPERVISOR] Server failure #{self.consecutive_failures}: {result.get('details')}", category="FAILURE")
            if self.consecutive_failures >= 5:
                success = restart_server(port=self.port)
                if success:
                    self.auto_restarts += 1
                    self.consecutive_failures = 0
                    result = execute_shell_health_check(port=self.port)
                    self.last_check_result = result

        # Record State
        state = self.get_telemetry(resources, anomalies)
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass

        return state

    def get_telemetry(self, resources: Optional[Dict[str, Any]] = None, anomalies: Optional[List[Dict[str, Any]]] = None) -> dict:
        uptime = round(time.time() - self.start_time, 1)
        res = resources or self.audit_resources_and_telemetry()
        lat_stats = self.latency_tracker.stats()

        return {
            "supervisor": "TANGO_AUTOMATED_WATCHDOG_SUPERVISOR_V2",
            "uptime_seconds": uptime,
            "total_checks": self.total_checks,
            "total_errors": self.total_errors,
            "auto_restarts": self.auto_restarts,
            "remediations_executed": self.remediations_executed,
            "status": self.last_check_result.get("status", "UNKNOWN"),
            "server_port": self.port,
            "server_pid": res["server_pid"],
            "server_memory_rss_mb": res["server_rss_mb"],
            "system_ram_available_mb": res["system_ram_available_mb"],
            "system_ram_cached_mb": res["system_ram_cached_mb"],
            "sqlite_wal_kb": res["sqlite_wal_kb"],
            "network_rx_kbps": res["network_rx_rate_kbps"],
            "network_tx_kbps": res["network_tx_rate_kbps"],
            "latency_profiler_us": lat_stats,
            "recent_anomalies_detected": len(anomalies or []),
            "last_check_timestamp": datetime.now(timezone.utc).isoformat(),
            "last_check_details": self.last_check_result.get("details", ""),
        }

    def start(self):
        self.running = True
        log_msg("INFO", f"Watchdog Supervisor daemon active on port {self.port} (interval: {self.interval}s)", category="SYSTEM")
        pid = os.getpid()
        with open(str(WATCHDOG_PID), "w") as f:
            f.write(str(pid))

        def handle_signal(signum, frame):
            log_msg("INFO", "Received termination signal. Stopping Watchdog Supervisor...", category="SYSTEM")
            self.running = False

        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

        while self.running:
            try:
                self.run_single_audit()
            except Exception as e:
                log_msg("ERROR", f"Exception in Watchdog audit loop: {e}", category="FAILURE")
            time.sleep(self.interval)

        pid_file = str(WATCHDOG_PID)
        if os.path.exists(pid_file):
            os.remove(pid_file)
        log_msg("INFO", "Watchdog Supervisor terminated cleanly.", category="SYSTEM")


def main():
    parser = argparse.ArgumentParser(description="Tango Automated HFT Watchdog Supervisor Daemon")
    parser.add_argument("--port", type=int, default=8000, help="Server port to supervise")
    parser.add_argument("--interval", type=float, default=3.0, help="Audit interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run single diagnostic check and output JSON")
    args = parser.parse_args()

    supervisor = WatchdogSupervisor(port=args.port, check_interval=args.interval)

    if args.once:
        state = supervisor.run_single_audit()
        print(json.dumps(state, indent=2))
        sys.exit(0 if state.get("status") == "HEALTHY" else 1)
    else:
        supervisor.start()


if __name__ == "__main__":
    main()
