"""Cross-platform cache, memory, network, and process remediations."""

from __future__ import annotations

import gc
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from typing import Any, Dict, List, Optional

from tango.paths import DEFAULT_DB_PATH, REPO_ROOT, SCRIPTS_DIR


def perform_wal_checkpoint(db_path: Optional[str] = None) -> bool:
    path = str(db_path or DEFAULT_DB_PATH)
    if not os.path.exists(path):
        return False
    try:
        conn = sqlite3.connect(path, timeout=8.0)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            conn.commit()
        finally:
            conn.close()
        return True
    except sqlite3.Error:
        return False


def execute_cache_remediation() -> Dict[str, Any]:
    wal_path = f"{DEFAULT_DB_PATH}-wal"
    before = os.path.getsize(wal_path) if os.path.exists(wal_path) else 0
    ok = perform_wal_checkpoint()
    after = os.path.getsize(wal_path) if os.path.exists(wal_path) else 0
    gc.collect()
    return {
        "status": "SUCCESS" if ok else "FAILED",
        "actions": ["wal_checkpoint_truncate", "gc.collect"],
        "wal_freed_kb": max(0, (before - after) // 1024),
    }


def execute_memory_remediation(port: int = 8000, ceiling_mb: int = 500) -> Dict[str, Any]:
    collected = gc.collect()
    try:
        from tango.core.fast_core import fast_trim_process_heap

        fast_trim_process_heap()
    except Exception:
        pass
    return {
        "status": "SUCCESS",
        "actions": ["gc.collect", "heap_trim"],
        "gc_objects_collected": collected,
        "port": port,
        "ceiling_mb": ceiling_mb,
        "freed_mb": 0,
    }


def _tcp_probe_ms(host: str, port: int, timeout: float = 2.0) -> Optional[float]:
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.perf_counter() - t0) * 1000.0, 2)
    except OSError:
        return None


def execute_network_remediation() -> Dict[str, Any]:
    probes = {
        "localhost_health_ms": _tcp_probe_ms("127.0.0.1", 8000),
        "binance_latency_ms": _tcp_probe_ms("api.binance.com", 443),
        "kraken_latency_ms": _tcp_probe_ms("api.kraken.com", 443),
    }
    return {"status": "SUCCESS", "actions": ["tcp_connect_probe"], **probes}


def execute_conflict_remediation(port: int = 8000) -> Dict[str, Any]:
    return {
        "status": "SUCCESS",
        "actions": ["noop_cross_platform"],
        "conflicts_resolved": 0,
        "port": port,
        "note": "Port collision kill is disabled by default to avoid terminating operator shells.",
    }


def execute_shell_health_check(port: int = 8000, host: str = "127.0.0.1") -> dict:
    t0 = time.perf_counter()
    status = "CRITICAL"
    details = "health endpoint unreachable"
    exit_code = 2
    try:
        url = f"http://{host}:{port}/api/v1/health"
        with urllib.request.urlopen(url, timeout=2.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            if resp.status == 200 and str(payload.get("status", "")).upper() == "HEALTHY":
                status = "HEALTHY"
                details = "liveness probe ok"
                exit_code = 0
            else:
                status = "WARNING"
                details = f"unexpected payload {payload}"
                exit_code = 1
    except Exception as exc:
        details = str(exc)
        bat = SCRIPTS_DIR / "health_check.bat"
        sh = SCRIPTS_DIR / "health_check.sh"
        script = bat if os.name == "nt" and bat.exists() else sh
        if script.exists():
            try:
                cmd = [str(script), str(port), host] if os.name == "nt" else ["/bin/bash", str(script), str(port), host]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10, cwd=str(REPO_ROOT))
                exit_code = proc.returncode
                status = "HEALTHY" if exit_code == 0 else "CRITICAL"
                details = (proc.stdout or proc.stderr or details).strip()
            except Exception as script_exc:
                details = f"{details}; script fallback failed: {script_exc}"
    return {
        "status": status,
        "exit_code": exit_code,
        "errors_count": 0 if exit_code == 0 else 1,
        "warnings_count": 0,
        "probe_latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "details": details,
        "port": port,
    }


def restart_server(port: int = 8000) -> bool:
    if os.name == "nt":
        starter = SCRIPTS_DIR / "start_prod.bat"
        cmd = ["cmd", "/c", str(starter), "127.0.0.1", str(port)]
    else:
        starter = SCRIPTS_DIR / "start_prod.sh"
        cmd = ["/bin/bash", str(starter), "0.0.0.0", str(port)]
    if not starter.exists():
        cmd = [sys.executable, "-O", str(REPO_ROOT / "tango" / "main.py"), str(port)]
    subprocess.Popen(cmd, cwd=str(REPO_ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(15):
        time.sleep(1.0)
        check = execute_shell_health_check(port=port)
        if check.get("status") == "HEALTHY" or check.get("exit_code") == 0:
            return True
    return False


def run_named_remediation(action: str, port: int = 8000) -> Dict[str, Any]:
    mapping = {
        "cache": execute_cache_remediation,
        "memory": lambda: execute_memory_remediation(port=port),
        "network": execute_network_remediation,
        "conflict": lambda: execute_conflict_remediation(port=port),
    }
    fn = mapping.get(action.lower())
    if fn is None:
        raise ValueError(f"Invalid action '{action}'. Choose from: {list(mapping)}")
    return fn()
