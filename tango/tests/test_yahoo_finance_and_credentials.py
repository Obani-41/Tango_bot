"""
Verification Suite for Yahoo Finance Market Data Ingest & Multi-Exchange Credentials.
Tests:
1. YahooFinanceAdapter live & synthetic market data ingestion, L2 book construction, and paper fills.
2. MultiExchangeGateway integration and symbol resolution for Yahoo Finance (YF:SPY, YAHOO:GC=F).
3. Centralized environment configuration and credential propagation across all venues (Binance, Bybit, OKX, etc.).
4. Testnet / Demo vs Live account mode switching.
"""

import pytest
import os
from decimal import Decimal
from tango.core.enums import ExchangeId, OrderSide, OrderType, OrderStatus
from tango.core.models import Order
from tango.exchanges.yahoo_finance_adapter import YahooFinanceAdapter
from tango.exchanges.gateway import MultiExchangeGateway
from tango.core.config import TangoConfig, get_config


@pytest.mark.anyio
async def test_yahoo_finance_adapter_connect_and_snapshot():
    adapter = YahooFinanceAdapter()
    connected = await adapter.connect()
    assert connected is True
    assert adapter.is_connected is True

    # Test market snapshot for SPY
    snap = await adapter.fetch_market_snapshot("SPY")
    assert "price" in snap
    assert snap["price"] > Decimal("0")
    assert "bid" in snap
    assert "ask" in snap
    assert snap["ask"] >= snap["bid"]

    await adapter.disconnect()
    assert adapter.is_connected is False


@pytest.mark.anyio
async def test_yahoo_finance_fetch_order_book_depth():
    adapter = YahooFinanceAdapter()
    await adapter.connect()

    book = await adapter.fetch_order_book("YF:QQQ", depth=5)
    assert book.symbol == "YF:QQQ"
    assert book.exchange == ExchangeId.YAHOO
    assert len(book.bids) == 5
    assert len(book.asks) == 5
    assert book.best_bid <= book.best_ask
    assert book.mid_price is not None and book.mid_price > 0

    await adapter.disconnect()


@pytest.mark.anyio
async def test_yahoo_finance_paper_order_execution():
    adapter = YahooFinanceAdapter()
    await adapter.connect()

    order = Order(
        client_order_id="TEST_YF_BUY_01",
        symbol="SPY",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10.0"),
        exchange=ExchangeId.YAHOO,
        strategy_id="TEST_STRAT",
    )

    executed = await adapter.submit_order(order)
    assert executed.status == OrderStatus.FILLED
    assert executed.filled_quantity == Decimal("10.0")
    assert executed.avg_fill_price > Decimal("0")

    # Check position recorded
    positions = await adapter.get_positions()
    assert len(positions) == 1
    assert positions[0].symbol == "SPY"
    assert positions[0].quantity == Decimal("10.0")

    # Cancel all
    canceled = await adapter.cancel_all_orders()
    assert canceled == 0  # Market order already filled

    # Flatten
    flattend = await adapter.flatten_positions()
    assert len(flattend) == 1
    assert flattend[0].side == OrderSide.SHORT

    remaining = await adapter.get_positions()
    assert len(remaining) == 0

    await adapter.disconnect()


def test_gateway_symbol_routing_and_yahoo_integration():
    gw = MultiExchangeGateway(testnet=True)
    assert ExchangeId.YAHOO in gw.adapters
    assert isinstance(gw.get_adapter(ExchangeId.YAHOO), YahooFinanceAdapter)

    # Test symbol routing
    assert gw.resolve_exchange_for_symbol("YF:SPY") == ExchangeId.YAHOO
    assert gw.resolve_exchange_for_symbol("YAHOO:GC=F") == ExchangeId.YAHOO
    assert gw.resolve_exchange_for_symbol("BTC/USDT") == ExchangeId.BINANCE
    assert gw.resolve_exchange_for_symbol("BYB:ETHUSDT") == ExchangeId.BYBIT
    assert gw.resolve_exchange_for_symbol("XAU/USD") == ExchangeId.EXNESS
    assert gw.resolve_exchange_for_symbol("R_75") == ExchangeId.DERIV


def test_centralized_configuration_and_credentials(monkeypatch):
    monkeypatch.setenv("TANGO_EXECUTION_MODE", "live")
    monkeypatch.setenv("BINANCE_API_KEY", "real_binance_key_999")
    monkeypatch.setenv("BINANCE_API_SECRET", "real_binance_secret_888")
    monkeypatch.setenv("BINANCE_TESTNET", "false")
    monkeypatch.setenv("OKX_API_KEY", "real_okx_key_111")
    monkeypatch.setenv("OKX_PASSPHRASE", "my_okx_passphrase")

    cfg = TangoConfig()
    assert cfg.is_live_mode is True
    assert cfg.binance.api_key == "real_binance_key_999"
    assert cfg.binance.api_secret == "real_binance_secret_888"
    assert cfg.binance.testnet is False
    assert cfg.okx.api_key == "real_okx_key_111"
    assert cfg.okx.passphrase == "my_okx_passphrase"
