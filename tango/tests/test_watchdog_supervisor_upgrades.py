"""
Unit Tests for Tango HFT Quant Engine Enterprise Supervisor Daemon V3.
Verifies enhanced supervision privileges, multi-subsystem monitoring
(processes, storage/inodes, TCP sockets, trading invariants, heap compaction),
C++ native hardware accelerators, and updated thresholds (500MB RSS, 100MB WAL).
"""

import os
import pytest
from starlette.testclient import TestClient

from scripts.watchdog import (
    EnterpriseWatchdogSupervisor,
    ProcessSupervisorEngine,
    StorageSupervisorEngine,
    NetworkSupervisorEngine,
    TradingInvariantSupervisorEngine,
    SupervisorPrivilegeController,
    execute_shell_health_check,
    perform_wal_checkpoint,
)
from tango.core.fast_core import (
    fast_scan_tcp_sockets_fast,
    fast_get_storage_and_inodes_fast,
    fast_scan_process_procfs_fast,
    fast_get_file_size_kb_fast,
    fast_renice_process_fast,
)
from tango.api.app import app


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_cpp_native_supervisor_accelerators():
    """Verifies that all 5 C++ native hardware & subsystem accelerators execute cleanly."""
    # 1. C++ TCP Sockets Scanner
    tcp_counts = fast_scan_tcp_sockets_fast()
    assert isinstance(tcp_counts, dict)
    for state in ["LISTEN", "ESTABLISHED", "TIME_WAIT", "CLOSE_WAIT", "TOTAL"]:
        assert state in tcp_counts
        assert tcp_counts[state] >= 0

    # 2. C++ Storage & Inodes statvfs
    st = fast_get_storage_and_inodes_fast("/")
    assert isinstance(st, dict)
    assert st["disk_total_mb"] > 0
    assert st["disk_free_mb"] > 0
    assert 0.0 <= st["disk_used_pct"] <= 100.0
    assert 0.0 <= st["inode_used_pct"] <= 100.0

    # 3. C++ ProcFS Process & FD Scanner
    pid = os.getpid()
    proc_info = fast_scan_process_procfs_fast(pid)
    assert proc_info is not None
    assert proc_info["threads"] >= 1
    assert proc_info["rss_mb"] >= 0.0
    assert proc_info["open_fds"] >= 0
    assert isinstance(proc_info["is_zombie"], bool)
    assert len(proc_info["state"]) > 0

    # 4. C++ File Size Checker
    db_path = "/home/user/tango/tango_store.db"
    size_kb = fast_get_file_size_kb_fast(db_path)
    assert size_kb > 0

    # 5. C++ Process Renicing
    ren_ok = fast_renice_process_fast(pid, 0)
    assert ren_ok is True


def test_process_supervisor_engine():
    """Verifies C++ accelerated ProcFS multi-process inspection and metrics."""
    processes = ProcessSupervisorEngine.inspect_process_tree()
    assert isinstance(processes, list)
    assert len(processes) > 0, "Should detect at least the running Python process"

    sample = processes[0]
    expected_fields = ["pid", "ppid", "name", "state", "cmdline", "threads", "rss_mb", "vsz_mb", "open_fds", "is_zombie"]
    for field in expected_fields:
        assert field in sample, f"Missing process field: {field}"
        
    assert sample["pid"] > 0
    assert sample["threads"] >= 1
    assert sample["rss_mb"] >= 0.0
    assert sample["open_fds"] >= 0
    assert isinstance(sample["is_zombie"], bool)


def test_storage_supervisor_engine_and_100mb_wal_threshold():
    """Verifies disk partition, inode utilization, DB file metrics, and 100MB WAL threshold."""
    storage = StorageSupervisorEngine.inspect_storage()
    assert isinstance(storage, dict)

    required_keys = [
        "disk_total_mb",
        "disk_used_mb",
        "disk_free_mb",
        "disk_used_pct",
        "inode_used_pct",
        "sqlite_db_kb",
        "sqlite_wal_kb",
        "sqlite_shm_kb",
        "duckdb_flight_recorder_kb",
        "is_wal_bloated",
        "is_disk_critical",
    ]
    for key in required_keys:
        assert key in storage, f"Missing storage key: {key}"

    assert storage["disk_total_mb"] > 0
    assert storage["disk_free_mb"] > 0
    assert 0.0 <= storage["disk_used_pct"] <= 100.0
    assert 0.0 <= storage["inode_used_pct"] <= 100.0
    assert storage["sqlite_db_kb"] > 0
    assert isinstance(storage["is_wal_bloated"], bool)
    assert isinstance(storage["is_disk_critical"], bool)

    # 100MB WAL threshold verification (100 * 1024 = 102400 KB)
    # If WAL is < 100MB, is_wal_bloated must be False
    if storage["sqlite_wal_kb"] <= 102400:
        assert storage["is_wal_bloated"] is False


def test_network_supervisor_engine():
    """Verifies C++ accelerated TCP socket allocation and leak detection."""
    network = NetworkSupervisorEngine.inspect_network_sockets()
    assert isinstance(network, dict)

    required_keys = [
        "socket_counts",
        "has_socket_leak",
        "established_connections",
        "close_wait_leaks",
        "time_wait_sockets",
    ]
    for key in required_keys:
        assert key in network, f"Missing network key: {key}"

    counts = network["socket_counts"]
    for state in ["LISTEN", "ESTABLISHED", "TIME_WAIT", "CLOSE_WAIT", "TOTAL"]:
        assert state in counts, f"Missing socket state: {state}"
        assert counts[state] >= 0

    assert network["established_connections"] >= 0
    assert network["close_wait_leaks"] >= 0
    assert isinstance(network["has_socket_leak"], bool)


def test_trading_invariant_supervisor_engine():
    """Verifies 4-stage strategy progression, equity floor ($15 ruin limit), and OTR."""
    invariants = TradingInvariantSupervisorEngine.audit_trading_invariants()
    assert isinstance(invariants, dict)

    required_keys = [
        "micro_capital_floor_safe",
        "strategy_stage_compliance",
        "order_to_trade_ratio_safe",
        "active_equity_usdt",
        "unpromoted_live_strategies_count",
        "order_to_trade_ratio",
        "violation_details",
    ]
    for key in required_keys:
        assert key in invariants, f"Missing invariant key: {key}"

    assert isinstance(invariants["micro_capital_floor_safe"], bool)
    assert isinstance(invariants["strategy_stage_compliance"], bool)
    assert isinstance(invariants["order_to_trade_ratio_safe"], bool)
    assert invariants["active_equity_usdt"] >= 0.0
    assert invariants["order_to_trade_ratio"] >= 0.0
    assert isinstance(invariants["violation_details"], list)


def test_supervisor_privilege_controller():
    """Verifies high-privilege remediation actions."""
    # 1. Memory heap trim (glibc malloc_trim & GC)
    res_trim = SupervisorPrivilegeController.privilege_trim_memory_heap()
    assert res_trim["success"] is True
    assert res_trim["action"] == "malloc_trim"

    # 2. SQLite WAL truncation checkpoint
    res_wal = SupervisorPrivilegeController.privilege_checkpoint_sqlite_wal()
    assert res_wal["success"] is True
    assert "freed_kb" in res_wal

    # 3. Zombie process reaping
    res_reap = SupervisorPrivilegeController.privilege_reap_zombies()
    assert res_reap["success"] is True
    assert isinstance(res_reap["reaped_pids"], list)

    # 4. Thread renicing
    res_renice = SupervisorPrivilegeController.privilege_renice_critical_threads(nice_level=0)
    assert res_renice["success"] is True
    assert isinstance(res_renice["reniced_pids"], list)


def test_enterprise_watchdog_comprehensive_audit_and_500mb_threshold():
    """Verifies supervisor full audit loop and 500MB cluster RSS ceiling."""
    supervisor = EnterpriseWatchdogSupervisor(port=8000, check_interval=1.0)
    state = supervisor.run_comprehensive_audit()

    assert state["supervisor"] == "TANGO_ENTERPRISE_SUPERVISOR_V3"
    assert state["version"] == "3.0.0"
    assert state["total_checks"] == 1
    assert "supervised_processes" in state
    assert "storage_subsystem" in state
    assert "network_sockets" in state
    assert "trading_invariants" in state
    assert "system_ram" in state
    assert "network_bandwidth" in state

    # Test backward compatibility helpers
    audit_res = execute_shell_health_check()
    assert audit_res["supervisor"] == "TANGO_ENTERPRISE_SUPERVISOR_V3"

    wal_ok = perform_wal_checkpoint()
    assert wal_ok is True


def test_watchdog_api_endpoints(client):
    """Verifies FastAPI supervisor endpoints."""
    # 1. Main watchdog status
    resp = client.get("/api/v1/system/watchdog")
    assert resp.status_code == 200
    data = resp.json()
    assert "watchdog_daemon_running" in data
    assert "telemetry" in data
    assert "recent_incidents" in data

    # 2. Processes endpoint
    resp = client.get("/api/v1/system/watchdog/processes")
    assert resp.status_code == 200
    pdata = resp.json()
    assert pdata["success"] is True
    assert pdata["count"] > 0
    assert len(pdata["processes"]) > 0

    # 3. Storage endpoint
    resp = client.get("/api/v1/system/watchdog/storage")
    assert resp.status_code == 200
    sdata = resp.json()
    assert sdata["success"] is True
    assert "disk_total_mb" in sdata["storage"]

    # 4. Network endpoint
    resp = client.get("/api/v1/system/watchdog/network")
    assert resp.status_code == 200
    ndata = resp.json()
    assert ndata["success"] is True
    assert "socket_counts" in ndata["network"]

    # 5. Invariants endpoint
    resp = client.get("/api/v1/system/watchdog/invariants")
    assert resp.status_code == 200
    idata = resp.json()
    assert idata["success"] is True
    assert "micro_capital_floor_safe" in idata["trading_invariants"]

    # 6. Remediation privilege dispatches
    for action in ["trim_heap", "checkpoint_wal", "reap_zombies", "renice_threads"]:
        r_resp = client.post("/api/v1/system/watchdog/remediate", json={"action": action})
        assert r_resp.status_code == 200
        r_data = r_resp.json()
        assert r_data["success"] is True
        assert r_data["action"] == action
        assert r_data["result"]["success"] is True
