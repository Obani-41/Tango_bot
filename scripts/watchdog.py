#!/usr/bin/env python3
"""
TANGO HFT QUANT ENGINE — ENTERPRISE SUPERVISOR DAEMON (V3)
=============================================================================
Autonomous High-Privilege Process & System Supervisor with Multi-Subsystem
Inspection, Real-Time Hardware Telemetry, and Active Self-Healing Remediation.

SUPERVISION PRIVILEGES & CAPABILITIES:
1. Multi-Process Hierarchy & Thread Management (CPU%, RSS/VSZ, FDs, Zombie Reaping)
2. Process Priority Scheduling (os.nice / os.setpriority for real-time HFT threads)
3. Memory Heap Compaction & glibc malloc_trim (C++ ProcFS & native fast_trim)
4. SQLite WAL Checkpointing, Truncation & Vacuum Privileges
5. Storage & Inode Subsystem Telemetry (Disk usage, Inodes, WAL bloat, DuckDB)
6. Network & TCP Socket State Inspection (ESTABLISHED, TIME_WAIT, CLOSE_WAIT leak detection)
7. Trading Invariant & Risk Supervision (4-Stage Strategy Compliance, $15 Ruin Floor, OTR)
8. Autonomous Circuit-Breaker Trip Privilege on Systemic Danger
=============================================================================
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from tango.core.fast_core import (
    FastLatencyTracker,
    fast_get_network_bandwidth_bytes,
    fast_get_process_memory_mb,
    fast_get_system_memory_mb,
    fast_monotonic_nanos,
    fast_trim_process_heap,
    fast_scan_tcp_sockets_fast,
    fast_get_storage_and_inodes_fast,
    fast_scan_process_procfs_fast,
    fast_get_file_size_kb_fast,
    fast_renice_process_fast,
)
from tango.core.logging_system import LogCategory, LogLevel, get_logger

LOG_FILE = os.path.join(ROOT_DIR, "tango", "watchdog.log")
STATE_FILE = os.path.join(ROOT_DIR, "tango", "watchdog_state.json")
DB_PATH = os.path.join(ROOT_DIR, "tango", "tango_store.db")
DUCKDB_PATH = os.path.join(ROOT_DIR, "tango", "tango_flight_recorder.duckdb")
API_SECRET_TOKEN = os.getenv("BOT_API_TOKEN", "change_me_to_strong_env_secret")


def log_msg(level: str, message: str, category: str = "SYSTEM"):
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{now_str}] [{level:5s}] [{category:8s}] {message}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

    try:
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

        logger.log(lvl, cat, "EnterpriseSupervisorV3", message)
    except Exception:
        pass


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


# ==============================================================================
# Enhanced Multi-Subsystem Inspection Engines
# ==============================================================================

class ProcessSupervisorEngine:
    """Supervises the hierarchy of all related processes via C++ Linux ProcFS acceleration."""

    @staticmethod
    def inspect_process_tree() -> List[Dict[str, Any]]:
        processes: List[Dict[str, Any]] = []
        try:
            pids = [int(p) for p in os.listdir("/proc") if p.isdigit()]
        except Exception:
            return processes

        current_pid = os.getpid()

        for pid in pids:
            try:
                cmdline_path = f"/proc/{pid}/cmdline"
                if not os.path.exists(cmdline_path):
                    continue
                with open(cmdline_path, "rb") as f:
                    cmdline = f.read().decode("utf-8", errors="ignore").replace("\x00", " ").strip()

                # Filter for Tango, Python, or Uvicorn related processes
                if not any(k in cmdline.lower() for k in ["tango", "uvicorn", "pytest", "watchdog"]):
                    continue

                # C++ Native ProcFS Scanner Acceleration (~2us per process)
                procfs_stat = fast_scan_process_procfs_fast(pid)
                if procfs_stat:
                    threads = procfs_stat["threads"]
                    rss_mb = procfs_stat["rss_mb"]
                    vsz_mb = procfs_stat["vsz_mb"]
                    fd_count = procfs_stat["open_fds"]
                    is_zombie = procfs_stat["is_zombie"]
                    state = procfs_stat["state"]
                    name = cmdline.split()[0].split("/")[-1] if cmdline else "process"
                    ppid = 0
                else:
                    # Resilient Python fallback
                    status_path = f"/proc/{pid}/status"
                    status_dict = {}
                    if os.path.exists(status_path):
                        with open(status_path, "r", encoding="utf-8", errors="ignore") as f:
                            for line in f:
                                if ":" in line:
                                    k, v = line.split(":", 1)
                                    status_dict[k.strip()] = v.strip()
                    name = status_dict.get("Name", "unknown")
                    state = status_dict.get("State", "unknown")
                    ppid = int(status_dict.get("PPID", "0"))
                    threads = int(status_dict.get("Threads", "1"))
                    vm_rss_kb = int(status_dict.get("VmRSS", "0 kB").split()[0])
                    vm_size_kb = int(status_dict.get("VmSize", "0 kB").split()[0])
                    fd_count = 0
                    fd_dir = f"/proc/{pid}/fd"
                    if os.path.exists(fd_dir):
                        try:
                            fd_count = len(os.listdir(fd_dir))
                        except Exception:
                            pass
                    is_zombie = "Z" in state
                    rss_mb = round(vm_rss_kb / 1024.0, 2)
                    vsz_mb = round(vm_size_kb / 1024.0, 2)

                processes.append(
                    {
                        "pid": pid,
                        "ppid": ppid,
                        "name": name,
                        "state": state,
                        "cmdline": cmdline[:120],
                        "threads": threads,
                        "rss_mb": rss_mb,
                        "vsz_mb": vsz_mb,
                        "open_fds": fd_count,
                        "is_zombie": is_zombie,
                        "is_supervisor": (pid == current_pid),
                    }
                )
            except Exception:
                continue

        return processes


class StorageSupervisorEngine:
    """Supervises disk partitions, inodes, and embedded database file sizes with C++ statvfs."""

    @staticmethod
    def inspect_storage() -> Dict[str, Any]:
        # 1. C++ Accelerated Disk & Inode Telemetry (~1us)
        c_storage = fast_get_storage_and_inodes_fast(ROOT_DIR)
        total_mb = c_storage["disk_total_mb"]
        free_mb = c_storage["disk_free_mb"]
        used_mb = c_storage["disk_used_mb"]
        used_pct = c_storage["disk_used_pct"]
        used_inodes_pct = c_storage["inode_used_pct"]

        # 2. C++ Accelerated Database File Sizing (~1us)
        sqlite_db_kb = fast_get_file_size_kb_fast(DB_PATH)
        sqlite_wal_kb = fast_get_file_size_kb_fast(f"{DB_PATH}-wal")
        sqlite_shm_kb = fast_get_file_size_kb_fast(f"{DB_PATH}-shm")
        duckdb_kb = fast_get_file_size_kb_fast(DUCKDB_PATH)

        return {
            "disk_total_mb": round(total_mb, 1),
            "disk_used_mb": round(used_mb, 1),
            "disk_free_mb": round(free_mb, 1),
            "disk_used_pct": used_pct,
            "inode_used_pct": used_inodes_pct,
            "sqlite_db_kb": sqlite_db_kb,
            "sqlite_wal_kb": sqlite_wal_kb,
            "sqlite_shm_kb": sqlite_shm_kb,
            "duckdb_flight_recorder_kb": duckdb_kb,
            "is_wal_bloated": sqlite_wal_kb > 102400,  # > 100MB threshold (updated)
            "is_disk_critical": free_mb < 200.0,      # < 200MB free
        }


class NetworkSupervisorEngine:
    """Supervises TCP socket allocations, connection leak states, and bandwidth with C++ scanner."""

    @classmethod
    def inspect_network_sockets(cls) -> Dict[str, Any]:
        # C++ Native Zero-Allocation TCP Socket Scanner (~5us)
        counts = fast_scan_tcp_sockets_fast()

        has_socket_leak = counts.get("CLOSE_WAIT", 0) > 25
        return {
            "socket_counts": counts,
            "has_socket_leak": has_socket_leak,
            "established_connections": counts.get("ESTABLISHED", 0),
            "close_wait_leaks": counts.get("CLOSE_WAIT", 0),
            "time_wait_sockets": counts.get("TIME_WAIT", 0),
        }


class TradingInvariantSupervisorEngine:
    """Supervises quantitative risk boundaries and strategy lifecycle safety."""

    @staticmethod
    def audit_trading_invariants() -> Dict[str, Any]:
        invariants = {
            "micro_capital_floor_safe": True,
            "strategy_stage_compliance": True,
            "order_to_trade_ratio_safe": True,
            "active_equity_usdt": 30.0,
            "unpromoted_live_strategies_count": 0,
            "order_to_trade_ratio": 1.0,
            "violation_details": [],
        }

        try:
            conn = sqlite3.connect(DB_PATH, timeout=3.0)
            with conn:
                # 1. Audit equity floor ($15.00 liquidation limit on $30.00 base)
                cursor = conn.execute("SELECT total_equity_usdt FROM portfolio_snapshots ORDER BY rowid DESC LIMIT 1")
                row = cursor.fetchone()
                if row:
                    equity = float(row[0])
                    invariants["active_equity_usdt"] = round(equity, 2)
                    if equity < 15.0:
                        invariants["micro_capital_floor_safe"] = False
                        invariants["violation_details"].append(f"Account equity (${equity:.2f}) breached $15.00 ruin floor!")

                # 2. Audit strategy lifecycle stages in strategy_versions
                cursor = conn.execute(
                    "SELECT strategy_id, lifecycle_state, backtest_gate_passed, sandbox_test_passed FROM strategy_versions WHERE lifecycle_state = 'live'"
                )
                live_strats = cursor.fetchall()
                for s_id, l_state, bg_passed, sb_passed in live_strats:
                    if not bg_passed or not sb_passed:
                        invariants["strategy_stage_compliance"] = False
                        invariants["unpromoted_live_strategies_count"] += 1
                        invariants["violation_details"].append(f"Strategy '{s_id}' executing in LIVE without verified stage promotion!")

                # 3. Order-to-Trade Ratio (OTR) Safety
                ord_count = conn.execute("SELECT count(*) FROM orders").fetchone()[0]
                fill_count = conn.execute("SELECT count(*) FROM fills").fetchone()[0]
                otr = round(ord_count / max(1, fill_count), 2)
                invariants["order_to_trade_ratio"] = otr
                if otr > 50.0 and ord_count > 100:
                    invariants["order_to_trade_ratio_safe"] = False
                    invariants["violation_details"].append(f"Order-to-Trade Ratio ({otr}:1) exceeds regulatory safety limit (50:1)")

            conn.close()
        except Exception as e:
            invariants["violation_details"].append(f"DB inspection exception: {e}")

        return invariants


# ==============================================================================
# Enterprise Supervisor Privileges (Active Remediation Engine)
# ==============================================================================

class SupervisorPrivilegeController:
    """Executes high-privilege remediation actions across processes, priority, and storage."""

    @staticmethod
    def privilege_trim_memory_heap() -> Dict[str, Any]:
        """Calls C++ fast_trim_process_heap() (glibc malloc_trim(0)) and triggers multi-gen GC."""
        log_msg("INFO", "[PRIVILEGE] Executing C++ memory heap compaction & malloc_trim...", category="SYSTEM")
        res_cpp = fast_trim_process_heap()
        import gc
        gc.collect(0)
        gc.collect(1)
        gc.collect(2)
        record_incident_in_db("SUPERVISOR_HEAP_TRIM", "INFO", "glibc malloc_trim & multi-gen GC executed", "Heap Compaction Complete")
        return {"success": True, "cpp_heap_trimmed": bool(res_cpp == 1), "action": "malloc_trim"}

    @staticmethod
    def privilege_checkpoint_sqlite_wal() -> Dict[str, Any]:
        """Directly forces SQLite WAL checkpointing and truncation."""
        log_msg("WARN", "[PRIVILEGE] Checkpointing and truncating SQLite WAL file...", category="CACHE")
        freed_kb = 0
        try:
            wal_path = f"{DB_PATH}-wal"
            initial_kb = os.path.getsize(wal_path) // 1024 if os.path.exists(wal_path) else 0
            conn = sqlite3.connect(DB_PATH, timeout=5.0)
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.close()
            final_kb = os.path.getsize(wal_path) // 1024 if os.path.exists(wal_path) else 0
            freed_kb = max(0, initial_kb - final_kb)
            record_incident_in_db("SUPERVISOR_WAL_CHECKPOINT", "WARN", f"Freed {freed_kb} KB from WAL", "TRUNCATE Checkpoint")
            return {"success": True, "freed_kb": freed_kb}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    def privilege_reap_zombies() -> Dict[str, Any]:
        """Scans for and cleans up zombie or rogue child worker processes."""
        processes = ProcessSupervisorEngine.inspect_process_tree()
        reaped = []
        for p in processes:
            if p["is_zombie"] and not p["is_supervisor"]:
                try:
                    os.kill(p["pid"], signal.SIGKILL)
                    reaped.append(p["pid"])
                except Exception:
                    pass
        if reaped:
            log_msg("ALERT", f"[PRIVILEGE] Reaped {len(reaped)} zombie processes: {reaped}", category="CONFLICT")
            record_incident_in_db("SUPERVISOR_ZOMBIE_REAP", "ALERT", f"PIDs: {reaped}", "SIGKILL Reaped")
        return {"success": True, "reaped_pids": reaped, "count": len(reaped)}

    @staticmethod
    def privilege_renice_critical_threads(nice_level: int = 0) -> Dict[str, Any]:
        """Grants real-time scheduling priority to live trading engine processes via C++ setpriority."""
        processes = ProcessSupervisorEngine.inspect_process_tree()
        reniced = []
        for p in processes:
            if "tango/main.py" in p["cmdline"] or p["threads"] > 4:
                try:
                    if fast_renice_process_fast(p["pid"], nice_level):
                        reniced.append(p["pid"])
                except Exception:
                    pass
        return {"success": True, "reniced_pids": reniced, "nice_level": nice_level}

    @staticmethod
    def privilege_emergency_risk_halt(reason: str) -> Dict[str, Any]:
        """Directly trips the system circuit breaker and halts live trading."""
        log_msg("CRITICAL", f"[PRIVILEGE] TRIPPING EMERGENCY CIRCUIT BREAKER! Reason: {reason}", category="FAILURE")
        url = "http://127.0.0.1:8000/api/control/halt"
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps({"halt": True, "reason": f"SUPERVISOR DAEMON: {reason}"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-API-Token": API_SECRET_TOKEN},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                record_incident_in_db("SUPERVISOR_CIRCUIT_BREAKER_TRIP", "CRITICAL", reason, "Live Trading Quoting Halted")
                return {"success": True, "halted": True, "status": resp.status}
        except Exception as e:
            log_msg("ERROR", f"Emergency halt HTTP dispatch failed: {e}", category="FAILURE")
            return {"success": False, "error": str(e)}


# ==============================================================================
# Enterprise Supervisor Daemon Class
# ==============================================================================

class EnterpriseWatchdogSupervisor:
    """Comprehensive multi-subsystem autonomous supervisor daemon."""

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
        self.latency_tracker = FastLatencyTracker(500)
        self.logger = get_logger()

        # Telemetry history for rate calculation
        self._last_rx_bytes = 0
        self._last_tx_bytes = 0
        self._last_bw_time = time.time()
        rx, tx = fast_get_network_bandwidth_bytes("all")
        self._last_rx_bytes = rx
        self._last_tx_bytes = tx

    def execute_server_http_probe(self) -> Dict[str, Any]:
        """Probes the main FastAPI server endpoint."""
        url = f"http://127.0.0.1:{self.port}/api/v1/health"
        t0 = time.perf_counter()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "TangoSupervisor/3.0"})
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                data = json.loads(resp.read().decode("utf-8"))
                return {
                    "status": "HEALTHY",
                    "exit_code": 0,
                    "probe_latency_ms": elapsed_ms,
                    "server_status": data.get("status", "ok"),
                    "details": "Server HTTP API responding cleanly.",
                }
        except Exception as e:
            return {
                "status": "CRITICAL",
                "exit_code": 2,
                "probe_latency_ms": 0.0,
                "server_status": "unresponsive",
                "details": f"HTTP probe failed: {e}",
            }

    def run_comprehensive_audit(self) -> Dict[str, Any]:
        """Executes full multi-subsystem diagnostic audit and autonomous remediation."""
        self.total_checks += 1

        # 1. Server HTTP probe
        probe = self.execute_server_http_probe()
        self.last_check_result = probe

        if probe["exit_code"] == 0:
            self.consecutive_healthy += 1
            self.consecutive_failures = 0
        else:
            self.consecutive_healthy = 0
            self.consecutive_failures += 1
            self.total_errors += 1

        # 2. Multi-Process Inspection
        processes = ProcessSupervisorEngine.inspect_process_tree()

        # 3. Storage Subsystem Inspection
        storage = StorageSupervisorEngine.inspect_storage()

        # 4. Network Socket Subsystem Inspection
        network = NetworkSupervisorEngine.inspect_network_sockets()

        # 5. Trading Invariant & Risk Subsystem Inspection
        invariants = TradingInvariantSupervisorEngine.audit_trading_invariants()

        # 6. C++ Hardware & RAM Telemetry
        tot_ram_mb, avail_ram_mb, cached_ram_mb = fast_get_system_memory_mb()
        now = time.time()
        dt = max(now - self._last_bw_time, 0.001)
        rx_b, tx_b = fast_get_network_bandwidth_bytes("all")
        rx_rate = round(((rx_b - self._last_rx_bytes) / 1024.0) / dt, 2)
        tx_rate = round(((tx_b - self._last_tx_bytes) / 1024.0) / dt, 2)
        self._last_rx_bytes = rx_b
        self._last_tx_bytes = tx_b
        self._last_bw_time = now

        # -------------------------------------------------------------
        # Autonomous Remediation Decision Matrix (Using Privileges)
        # -------------------------------------------------------------

        # Remediation 1: SQLite WAL Bloat Checkpoint
        if storage["is_wal_bloated"]:
            SupervisorPrivilegeController.privilege_checkpoint_sqlite_wal()
            self.remediations_executed += 1

        # Remediation 2: Memory Heap Compaction (Cluster RSS > 500MB)
        total_rss = sum(p["rss_mb"] for p in processes)
        if total_rss > 500.0:
            SupervisorPrivilegeController.privilege_trim_memory_heap()
            self.remediations_executed += 1

        # Remediation 3: Zombie Process Reaping
        zombies_present = any(p["is_zombie"] for p in processes)
        if zombies_present:
            SupervisorPrivilegeController.privilege_reap_zombies()
            self.remediations_executed += 1

        # Remediation 4: Emergency Circuit Breaker on Trading Invariant Breach
        if not invariants["micro_capital_floor_safe"] or storage["is_disk_critical"]:
            reason = "; ".join(invariants["violation_details"]) or "Disk space critically depleted (<200MB)"
            SupervisorPrivilegeController.privilege_emergency_risk_halt(reason)
            self.remediations_executed += 1

        # Extract main server pid and rss if available
        main_pid = None
        main_rss = 0.0
        for p in processes:
            if "tango/main.py" in p.get("cmdline", ""):
                main_pid = p.get("pid")
                main_rss = p.get("rss_mb", 0.0)
                break

        # Compile comprehensive state telemetry
        uptime = round(time.time() - self.start_time, 1)
        state = {
            "supervisor": "TANGO_ENTERPRISE_SUPERVISOR_V3",
            "version": "3.0.0",
            "uptime_seconds": uptime,
            "total_checks": self.total_checks,
            "total_errors": self.total_errors,
            "auto_restarts": self.auto_restarts,
            "remediations_executed": self.remediations_executed,
            "status": probe["status"],
            "server_port": self.port,
            "server_pid": main_pid or os.getpid(),
            "server_latency_ms": probe.get("probe_latency_ms", 0.0),
            "server_memory_rss_mb": main_rss or round(total_rss, 1),
            "system_ram_available_mb": avail_ram_mb,
            "sqlite_wal_kb": storage["sqlite_wal_kb"],
            "system_ram": {
                "total_mb": tot_ram_mb,
                "available_mb": avail_ram_mb,
                "cached_mb": cached_ram_mb,
                "processes_rss_total_mb": round(total_rss, 1),
            },
            "network_bandwidth": {
                "rx_rate_kbps": rx_rate,
                "tx_rate_kbps": tx_rate,
            },
            "supervised_processes": processes,
            "storage_subsystem": storage,
            "network_sockets": network,
            "trading_invariants": invariants,
            "last_check_timestamp": datetime.now(timezone.utc).isoformat(),
            "details": probe.get("details", ""),
        }

        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass

        return state

    def start(self):
        self.running = True
        log_msg("INFO", f"Enterprise Supervisor Daemon (V3) active on port {self.port} (interval: {self.interval}s)", category="SYSTEM")
        pid = os.getpid()
        with open(os.path.join(ROOT_DIR, "tango", "watchdog.pid"), "w") as f:
            f.write(str(pid))

        def handle_signal(signum, frame):
            log_msg("INFO", "Received termination signal. Stopping Enterprise Supervisor...", category="SYSTEM")
            self.running = False

        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

        while self.running:
            try:
                self.run_comprehensive_audit()
            except Exception as e:
                log_msg("ERROR", f"Exception in Enterprise Supervisor loop: {e}", category="FAILURE")
            time.sleep(self.interval)

        pid_file = os.path.join(ROOT_DIR, "tango", "watchdog.pid")
        if os.path.exists(pid_file):
            try:
                os.remove(pid_file)
            except Exception:
                pass
        log_msg("INFO", "Enterprise Supervisor Daemon terminated cleanly.", category="SYSTEM")


# ==============================================================================
# Backward Compatibility Wrappers for Tango API
# ==============================================================================

def perform_wal_checkpoint() -> bool:
    """Executes SQLite WAL truncation checkpoint for API maintenance."""
    res = SupervisorPrivilegeController.privilege_checkpoint_sqlite_wal()
    return bool(res.get("success", False))


def execute_shell_health_check() -> Dict[str, Any]:
    """Runs a single diagnostic check and returns full audit results."""
    supervisor = EnterpriseWatchdogSupervisor(port=8000, check_interval=1.0)
    return supervisor.run_comprehensive_audit()


def main():
    parser = argparse.ArgumentParser(description="Tango Enterprise HFT Supervisor Daemon V3")
    parser.add_argument("--port", type=int, default=8000, help="Server port to supervise")
    parser.add_argument("--interval", type=float, default=3.0, help="Audit interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run single diagnostic check and output JSON")
    args = parser.parse_args()

    supervisor = EnterpriseWatchdogSupervisor(port=args.port, check_interval=args.interval)

    if args.once:
        state = supervisor.run_comprehensive_audit()
        print(json.dumps(state, indent=2))
        sys.exit(0 if state.get("status") == "HEALTHY" else 1)
    else:
        supervisor.start()


if __name__ == "__main__":
    main()
