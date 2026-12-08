"""
Unit tests for Exchange Microstructure Guard & Edge-Case Handlers.
Covers:
1. Dynamic exchangeInfo filter quantization (tickSize, stepSize, minNotional).
2. Auto-Deleveraging (ADL) and forced liquidation user data stream reports.
3. Maintenance mode and Reduce-Only error code detection.
4. Multi-asset portfolio margin with collateral haircuts & MMR triggers.
5. EWMA server clock skew sync and dynamic recvWindow (-1021 recovery).
"""

from decimal import Decimal
import pytest
from tango.exchanges.microstructure_guard import (
    ExchangeSymbolFilter,
    ExchangeClockSync,
    MaintenanceModeDetector,
    MarketTradingMode,
    MultiAssetPortfolioMarginGuard,
    ADLLiquidationHandler,
)
from tango.core.models import Position
from tango.core.enums import ExchangeId, OrderSide


def test_symbol_filter_quantization_and_min_notional():
    # BTCUSDT with tickSize = 0.10, stepSize = 0.001, minNotional = 100.0
    f = ExchangeSymbolFilter(
        symbol="BTCUSDT",
        tick_size=Decimal("0.10"),
        step_size=Decimal("0.001"),
        min_notional=Decimal("100.0"),
        min_qty=Decimal("0.001"),
        max_qty=Decimal("100.0"),
    )

    # Test price quantization
    p = f.quantize_price(Decimal("67450.278"))
    assert p == Decimal("67450.30")

    # Test qty quantization
    q = f.quantize_qty(Decimal("0.0549"))
    assert q == Decimal("0.054")

    # Valid order check
    ok, reason = f.validate_order(p, q)
    assert ok is True
    assert reason == "VALID"

    # Below minNotional rejection check (e.g. qty = 0.001 -> notional = 67.45 < 100.0)
    ok2, reason2 = f.validate_order(Decimal("67450.00"), Decimal("0.001"))
    assert ok2 is False
    assert "below minNotional" in reason2


def test_exchange_clock_sync_ewma_and_recv_window():
    import time
    clock = ExchangeClockSync(default_recv_window_ms=5000, max_recv_window_ms=10000)

    # Simulated server is 150ms ahead of client
    client_now_ms = int(time.time() * 1000.0)
    server_time = client_now_ms + 150
    clock.update_server_time(server_time, round_trip_ms=20.0)

    synced_ts = clock.get_synced_timestamp_ms()
    assert synced_ts > 0
    assert clock.current_recv_window_ms == 5000

    # Simulate -1021 error with high latency spike
    clock.handle_1021_error(server_header_date_ms=server_time + 500)
    assert clock.current_recv_window_ms == 7000  # Widened to accommodate jitter


def test_maintenance_mode_and_reduce_only_detector():
    det = MaintenanceModeDetector()
    sym = "ETHUSDT"

    assert det.get_mode(sym) == MarketTradingMode.NORMAL

    # Exchange reports Reduce-Only order rejected (-4131)
    mode1 = det.evaluate_error_code(sym, -4131, "ReduceOnly Order is rejected")
    assert mode1 == MarketTradingMode.CLOSE_ONLY
    assert det.get_mode(sym) == MarketTradingMode.CLOSE_ONLY

    # Exchange enters scheduled system maintenance (-1001)
    mode2 = det.evaluate_error_code(sym, -1001, "Internal error; system maintenance")
    assert mode2 == MarketTradingMode.MAINTENANCE
    assert det.get_mode(sym) == MarketTradingMode.MAINTENANCE

    # Post-only restricted mode (Bybit 110043)
    mode3 = det.evaluate_error_code("SOLUSDT", 110043, "Contract in post-only mode")
    assert mode3 == MarketTradingMode.POST_ONLY_RESTRICTED


def test_portfolio_margin_haircuts_and_mmr_circuit_breaker():
    guard = MultiAssetPortfolioMarginGuard()

    # Portfolio holding 10,000 USDT, 1.0 BTC, and 10.0 ETH
    balances = {
        "USDT": Decimal("10000.00"),
        "BTC": Decimal("1.0"),   # 5% haircut
        "ETH": Decimal("10.0"),  # 10% haircut
    }
    prices = {
        "BTCUSDT": Decimal("60000.00"),
        "ETHUSDT": Decimal("3000.00"),
    }

    # USDT: 10,000 * 1.0 = 10,000
    # BTC:  1.0 * 60,000 * 0.95 = 57,000
    # ETH:  10.0 * 3,000 * 0.90 = 27,000
    # Total effective equity = 10,000 + 57,000 + 27,000 = 94,000
    effective_eq = guard.compute_effective_equity(balances, prices)
    assert effective_eq == Decimal("94000.00")

    # Safe MMR (MMR = 30,000 / 94,000 = 31.9%)
    mmr, status = guard.evaluate_margin_ratio(Decimal("30000.00"), effective_eq)
    assert status == "HEALTHY"

    # Warning MMR (MMR = 70,000 / 94,000 = 74.4%)
    mmr_warn, status_warn = guard.evaluate_margin_ratio(Decimal("70000.00"), effective_eq)
    assert status_warn == "WARNING_DE_RISK"

    # Critical MMR (MMR = 80,000 / 94,000 = 85.1% > 80% threshold)
    mmr_crit, status_crit = guard.evaluate_margin_ratio(Decimal("80000.00"), effective_eq)
    assert status_crit == "CRITICAL_HALT_NEW_RISK"


def test_adl_and_liquidation_handler():
    handler = ADLLiquidationHandler()

    class DummyOrder:
        def __init__(self, oid, symbol):
            self.client_order_id = oid
            self.symbol = symbol

    pos = Position(
        symbol="BTC/USDT",
        exchange=ExchangeId.BINANCE,
        side=OrderSide.LONG,
        quantity=Decimal("1.5"),
        entry_price=Decimal("65000.00"),
        current_price=Decimal("67000.00"),
    )
    positions = {"BTC/USDT": pos}
    open_orders = {
        "ord_1": DummyOrder("ord_1", "BTC/USDT"),
        "ord_2": DummyOrder("ord_2", "ETH/USDT"),
    }

    # Simulate incoming ADL event from Binance User Data Stream
    adl_event = {
        "e": "ORDER_TRADE_UPDATE",
        "o": {
            "s": "BTC/USDT",
            "X": "ADL",
            "l": "1.0",
            "L": "67500.00",
        }
    }

    result = handler.process_execution_report(adl_event["o"], positions, open_orders)
    assert result["action"] == "FORCED_ADL_PROCESSED"
    assert result["forced_qty"] == "1.0"
    assert pos.quantity == Decimal("0.5")  # Position cleanly decremented to 0.5
    assert "ord_1" in result["canceled_dangling_orders"]
    assert "ord_1" not in open_orders  # Canceled open order on BTC/USDT
    assert "ord_2" in open_orders      # Untouched open order on ETH/USDT
    assert handler.adl_events_handled == 1
