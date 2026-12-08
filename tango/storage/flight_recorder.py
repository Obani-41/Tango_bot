"""
High-Speed Embedded DuckDB / Parquet Flight Recorder.
Provides append-only tick, order, fill, and telemetry logging with zero-copy SQL analytics
and instant Parquet exports for personal algorithmic trading at $0 infrastructure cost.
"""

from __future__ import annotations
import os
import time
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import duckdb

logger = logging.getLogger("TangoFlightRecorder")

DEFAULT_FLIGHT_DB_PATH = "/home/user/tango/tango_flight_recorder.duckdb"


class TangoFlightRecorder:
    """
    Embedded high-performance telemetry and tick flight recorder backed by DuckDB.
    Supports in-memory batching, vectorized commits, and instantaneous SQL analytics.
    """

    def __init__(self, db_path: str = DEFAULT_FLIGHT_DB_PATH, batch_size: int = 200):
        self.db_path = db_path
        self.batch_size = batch_size
        self._init_db()

        # In-memory write buffers for sub-millisecond hot-path logging
        self._tick_buffer: List[tuple] = []
        self._order_buffer: List[tuple] = []
        self._fill_buffer: List[tuple] = []
        self._telemetry_buffer: List[tuple] = []

    def _init_db(self) -> None:
        self.conn = duckdb.connect(self.db_path)
        self.conn.execute("PRAGMA threads=2;")

        # 1. Ticks Table
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS flight_ticks (
                symbol VARCHAR,
                exchange VARCHAR,
                bid DOUBLE,
                ask DOUBLE,
                mid DOUBLE,
                spread DOUBLE,
                timestamp_ms BIGINT
            );
        """)

        # 2. Orders Table
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS flight_orders (
                order_id VARCHAR PRIMARY KEY,
                symbol VARCHAR,
                exchange VARCHAR,
                direction INTEGER,
                qty DOUBLE,
                entry_price DOUBLE,
                stop_loss DOUBLE,
                take_profit DOUBLE,
                status VARCHAR,
                timestamp_ms BIGINT
            );
        """)

        # 3. Fills Table
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS flight_fills (
                fill_id VARCHAR PRIMARY KEY,
                order_id VARCHAR,
                symbol VARCHAR,
                side VARCHAR,
                fill_price DOUBLE,
                fill_qty DOUBLE,
                fee_dollar DOUBLE,
                slippage_bps DOUBLE,
                realized_pnl DOUBLE,
                timestamp_ms BIGINT
            );
        """)

        # 4. Telemetry Snapshots Table
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS flight_telemetry (
                timestamp_ms BIGINT,
                equity DOUBLE,
                locked DOUBLE,
                free DOUBLE,
                daily_pnl DOUBLE,
                portfolio_heat_pct DOUBLE
            );
        """)

    def record_tick(
        self,
        symbol: str,
        exchange: str,
        bid: float,
        ask: float,
        timestamp_ms: Optional[int] = None,
    ) -> None:
        ts = timestamp_ms or int(time.time() * 1000)
        mid = (bid + ask) * 0.5
        spread = max(0.0, ask - bid)
        self._tick_buffer.append((symbol, exchange, bid, ask, mid, spread, ts))
        if len(self._tick_buffer) >= self.batch_size:
            self.flush_ticks()

    def record_order(
        self,
        order_id: str,
        symbol: str,
        exchange: str,
        direction: int,
        qty: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        status: str = "SUBMITTED",
        timestamp_ms: Optional[int] = None,
    ) -> None:
        ts = timestamp_ms or int(time.time() * 1000)
        self._order_buffer.append((
            order_id, symbol, exchange, direction, qty,
            entry_price, stop_loss, take_profit, status, ts
        ))
        if len(self._order_buffer) >= 20:
            self.flush_orders()

    def record_fill(
        self,
        fill_id: str,
        order_id: str,
        symbol: str,
        side: str,
        fill_price: float,
        fill_qty: float,
        fee_dollar: float = 0.0,
        slippage_bps: float = 0.0,
        realized_pnl: float = 0.0,
        timestamp_ms: Optional[int] = None,
    ) -> None:
        ts = timestamp_ms or int(time.time() * 1000)
        self._fill_buffer.append((
            fill_id, order_id, symbol, side,
            fill_price, fill_qty, fee_dollar, slippage_bps, realized_pnl, ts
        ))
        self.flush_fills()

    def record_telemetry(
        self,
        equity: float,
        locked: float,
        free: float,
        daily_pnl: float = 0.0,
        portfolio_heat_pct: float = 0.0,
        timestamp_ms: Optional[int] = None,
    ) -> None:
        ts = timestamp_ms or int(time.time() * 1000)
        self._telemetry_buffer.append((
            ts, equity, locked, free, daily_pnl, portfolio_heat_pct
        ))
        if len(self._telemetry_buffer) >= 50:
            self.flush_telemetry()

    def flush_ticks(self) -> int:
        if not self._tick_buffer:
            return 0
        count = len(self._tick_buffer)
        self.conn.executemany(
            "INSERT INTO flight_ticks VALUES (?, ?, ?, ?, ?, ?, ?)",
            self._tick_buffer
        )
        self._tick_buffer.clear()
        return count

    def flush_orders(self) -> int:
        if not self._order_buffer:
            return 0
        count = len(self._order_buffer)
        self.conn.executemany(
            "INSERT OR REPLACE INTO flight_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            self._order_buffer
        )
        self._order_buffer.clear()
        return count

    def flush_fills(self) -> int:
        if not self._fill_buffer:
            return 0
        count = len(self._fill_buffer)
        self.conn.executemany(
            "INSERT OR REPLACE INTO flight_fills VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            self._fill_buffer
        )
        self._fill_buffer.clear()
        return count

    def flush_telemetry(self) -> int:
        if not self._telemetry_buffer:
            return 0
        count = len(self._telemetry_buffer)
        self.conn.executemany(
            "INSERT INTO flight_telemetry VALUES (?, ?, ?, ?, ?, ?)",
            self._telemetry_buffer
        )
        self._telemetry_buffer.clear()
        return count

    def flush_all(self) -> None:
        self.flush_ticks()
        self.flush_orders()
        self.flush_fills()
        self.flush_telemetry()

    # --------------------------------------------------------------------------
    # ZERO-COPY INSTANTANEOUS SQL ANALYTICS
    # --------------------------------------------------------------------------

    def get_fill_slippage_analysis(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        self.flush_fills()
        query = """
            SELECT
                COUNT(*) as fill_count,
                COALESCE(AVG(slippage_bps), 0.0) as avg_slippage_bps,
                COALESCE(MAX(slippage_bps), 0.0) as max_adverse_slippage_bps,
                COALESCE(SUM(fee_dollar), 0.0) as total_fees_usd,
                COALESCE(SUM(realized_pnl), 0.0) as total_realized_pnl
            FROM flight_fills
        """
        params = []
        if symbol:
            query += " WHERE symbol = ?"
            params.append(symbol)

        res = self.conn.execute(query, params).fetchone()
        return {
            "fill_count": int(res[0]),
            "avg_slippage_bps": round(float(res[1]), 2),
            "max_adverse_slippage_bps": round(float(res[2]), 2),
            "total_fees_usd": round(float(res[3]), 4),
            "total_realized_pnl": round(float(res[4]), 4),
        }

    def get_pnl_summary(self) -> Dict[str, Any]:
        self.flush_fills()
        res = self.conn.execute("""
            SELECT
                COUNT(*) as total_trades,
                COALESCE(SUM(CASE WHEN realized_pnl > 0 THEN 1 ELSE 0 END), 0) as win_count,
                COALESCE(SUM(CASE WHEN realized_pnl < 0 THEN 1 ELSE 0 END), 0) as loss_count,
                COALESCE(SUM(CASE WHEN realized_pnl > 0 THEN realized_pnl ELSE 0.0 END), 0.0) as gross_profit,
                COALESCE(ABS(SUM(CASE WHEN realized_pnl < 0 THEN realized_pnl ELSE 0.0 END)), 0.0) as gross_loss,
                COALESCE(SUM(realized_pnl), 0.0) as net_realized_pnl
            FROM flight_fills
        """).fetchone()

        trades = int(res[0])
        wins = int(res[1])
        losses = int(res[2])
        profit = float(res[3])
        loss = float(res[4])
        net_pnl = float(res[5])

        win_rate = (wins / trades * 100.0) if trades > 0 else 0.0
        profit_factor = (profit / loss) if loss > 0 else (float("inf") if profit > 0 else 1.0)

        return {
            "total_trades": trades,
            "wins": wins,
            "losses": losses,
            "win_rate_pct": round(win_rate, 2),
            "gross_profit": round(profit, 2),
            "gross_loss": round(loss, 2),
            "profit_factor": round(profit_factor, 2) if profit_factor != float("inf") else "INF",
            "net_realized_pnl": round(net_pnl, 2),
        }

    def export_parquet(self, table_name: str, output_path: str) -> str:
        """Exports any flight recorder table directly into compressed Apache Parquet format."""
        self.flush_all()
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        query = f"COPY (SELECT * FROM {table_name}) TO '{output_path}' (FORMAT PARQUET, COMPRESSION ZSTD);"
        self.conn.execute(query)
        logger.info("Exported table %s to Parquet: %s", table_name, output_path)
        return output_path

    def close(self) -> None:
        self.flush_all()
        self.conn.close()
