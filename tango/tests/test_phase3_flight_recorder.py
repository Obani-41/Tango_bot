"""
Unit Tests for Phase 3: Embedded DuckDB and Parquet Flight Recorder.
"""

import os
import pytest
from tango.storage.flight_recorder import TangoFlightRecorder


class TestTangoFlightRecorder:
    @pytest.fixture
    def recorder(self, tmp_path):
        db_file = str(tmp_path / "test_flight.duckdb")
        rec = TangoFlightRecorder(db_path=db_file, batch_size=5)
        yield rec
        rec.close()

    def test_record_ticks_and_flush(self, recorder):
        for i in range(12):
            recorder.record_tick(
                symbol="BTCUSDT",
                exchange="binance",
                bid=60000.0 + i,
                ask=60001.0 + i,
                timestamp_ms=1700000000000 + i * 1000,
            )
        recorder.flush_ticks()

        rows = recorder.conn.execute("SELECT COUNT(*) FROM flight_ticks").fetchone()[0]
        assert rows == 12

    def test_record_orders_and_fills_and_pnl_summary(self, recorder):
        # 1. Record orders
        recorder.record_order(
            order_id="ord_01",
            symbol="BTCUSDT",
            exchange="binance",
            direction=1,
            qty=0.01,
            entry_price=60000.0,
            stop_loss=59500.0,
            take_profit=61000.0,
        )
        recorder.record_order(
            order_id="ord_02",
            symbol="ETHUSDT",
            exchange="binance",
            direction=-1,
            qty=0.1,
            entry_price=3000.0,
            stop_loss=3050.0,
            take_profit=2900.0,
        )

        # 2. Record fills: 1 winning trade ($10), 1 losing trade (-$4)
        recorder.record_fill(
            fill_id="fill_01",
            order_id="ord_01",
            symbol="BTCUSDT",
            side="BUY",
            fill_price=60001.0,
            fill_qty=0.01,
            fee_dollar=0.30,
            slippage_bps=1.2,
            realized_pnl=10.0,
        )
        recorder.record_fill(
            fill_id="fill_02",
            order_id="ord_02",
            symbol="ETHUSDT",
            side="SELL",
            fill_price=2999.0,
            fill_qty=0.1,
            fee_dollar=0.15,
            slippage_bps=1.5,
            realized_pnl=-4.0,
        )

        # 3. Analyze slippage
        analysis = recorder.get_fill_slippage_analysis()
        assert analysis["fill_count"] == 2
        assert analysis["avg_slippage_bps"] == 1.35
        assert analysis["max_adverse_slippage_bps"] == 1.5
        assert analysis["total_fees_usd"] == 0.45

        # 4. Analyze PnL & Profit Factor
        pnl = recorder.get_pnl_summary()
        assert pnl["total_trades"] == 2
        assert pnl["wins"] == 1
        assert pnl["losses"] == 1
        assert pnl["win_rate_pct"] == 50.0
        assert pnl["gross_profit"] == 10.0
        assert pnl["gross_loss"] == 4.0
        assert pnl["profit_factor"] == 2.5
        assert pnl["net_realized_pnl"] == 6.0

    def test_parquet_export(self, recorder, tmp_path):
        for i in range(5):
            recorder.record_tick(
                symbol="SOLUSDT",
                exchange="binance",
                bid=150.0 + i,
                ask=150.02 + i,
            )
        export_file = str(tmp_path / "sol_ticks.parquet")
        exported_path = recorder.export_parquet("flight_ticks", export_file)
        assert os.path.exists(exported_path)
        assert os.path.getsize(exported_path) > 0
