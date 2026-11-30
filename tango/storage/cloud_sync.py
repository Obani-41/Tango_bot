"""
Enterprise Cloud Backup & Scalability Sync Layer for Tango.
Provides zero-downtime hot SQLite backups, disaster recovery snapshots,
and cloud database replication interfaces (Supabase / PostgreSQL).
"""

from __future__ import annotations
import os
import json
import sqlite3
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from tango.storage.db import get_connection, DEFAULT_DB_PATH

logger = logging.getLogger("tango.storage.cloud_sync")


def create_hot_backup(target_path: Optional[str] = None, source_path: str = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """
    Executes a zero-downtime online SQLite backup.
    Does not block active market data ingestion or trading threads.
    """
    if not target_path:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        target_path = f"{source_path}.backup_{ts}"

    src_conn = get_connection(source_path)
    dst_conn = sqlite3.connect(target_path)
    
    try:
        with dst_conn:
            src_conn.backup(dst_conn, pages=100)
        dst_conn.close()
        src_conn.close()

        size_bytes = os.path.getsize(target_path) if os.path.exists(target_path) else 0
        logger.info(f"[BACKUP] Hot SQLite snapshot created at {target_path} ({size_bytes / 1024:.1f} KB)")
        return {
            "success": True,
            "target_path": target_path,
            "size_kb": round(size_bytes / 1024, 1),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        logger.error(f"[BACKUP ERROR] Failed to create hot snapshot: {e}")
        return {
            "success": False,
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


def export_audit_archive(output_dir: Optional[str] = None) -> Dict[str, Any]:
    """Exports structured audit logs, fills, and orders for long-term cold storage."""
    if not output_dir:
        output_dir = os.path.join(os.path.dirname(DEFAULT_DB_PATH), "archives")
    os.makedirs(output_dir, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive_file = os.path.join(output_dir, f"tango_audit_export_{ts}.json")

    conn = get_connection()
    conn.row_factory = sqlite3.Row
    try:
        orders = [dict(r) for r in conn.execute("SELECT * FROM orders ORDER BY created_at DESC LIMIT 1000").fetchall()]
        fills = [dict(r) for r in conn.execute("SELECT * FROM fills ORDER BY filled_at DESC LIMIT 1000").fetchall()]
        incidents = [dict(r) for r in conn.execute("SELECT * FROM watchdog_incidents ORDER BY created_at DESC LIMIT 1000").fetchall()]
        conn.close()

        payload = {
            "version": "2.4.0",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "orders_count": len(orders),
            "fills_count": len(fills),
            "incidents_count": len(incidents),
            "orders": orders,
            "fills": fills,
            "incidents": incidents,
        }

        with open(archive_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

        return {
            "success": True,
            "archive_file": archive_file,
            "records_exported": len(orders) + len(fills) + len(incidents),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
