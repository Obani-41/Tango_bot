"""
Unit & Integration Tests for Institutional Multi-Exchange Scaling.
Verifies:
1. Bybit V5 Unified Trading Account Adapter
2. Coinbase Advanced Trade v3 Adapter
3. OKX V5 Unified Account Adapter
4. Kucoin Spot & Futures Adapter
5. MultiExchangeGateway 8-Venue Smart Order Routing (SOR)
6. Multi-Venue Liquidity Distribution & Balance Aggregation ($10,000+ Scaling)
"""

import asyncio
from decimal import Decimal
import pytest

from tango.core.enums import ExchangeId, OrderSide, OrderType, OrderStatus
from tango.core.models import Order
from tango.exchanges.bybit_adapter import BybitAdapter
from tango.exchanges.coinbase_adapter import CoinbaseAdapter
from tango.exchanges.okx_adapter import OKXAdapter
from tango.exchanges.kucoin_adapter import KucoinAdapter
from tango.exchanges.gateway import MultiExchangeGateway


def test_bybit_adapter_lifecycle():
    async def _run():
        adapter = BybitAdapter(testnet=True)
        assert await adapter.connect()
        assert adapter.is_connected
        assert adapter.exchange_id == ExchangeId.BYBIT

        # Test HMAC-SHA256 signature generator
        sig = adapter._sign_v5(timestamp=1700000000000, payload_str='{"category":"linear"}')
        assert len(sig) == 64  # SHA256 hex length

        # Submit limit order
        order = Order(
            client_order_id="BYB_TEST_ORD_1",
            symbol="BTCUSDT",
            side=OrderSide.LONG,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.05"),
            price=Decimal("67400.00"),
            exchange=ExchangeId.BYBIT,
        )
        submitted = await adapter.submit_order(order)
        assert submitted.status == OrderStatus.OPEN
        assert "BYB_TEST_ORD_1" in adapter._open_orders

        # Cancel order
        assert await adapter.cancel_order("BYB_TEST_ORD_1", "BTCUSDT")
        assert "BYB_TEST_ORD_1" not in adapter._open_orders

        # Test market fill and position flattening
        market_order = Order(
            client_order_id="BYB_TEST_MKT_1",
            symbol="BTCUSDT",
            side=OrderSide.LONG,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.10"),
            price=Decimal("67480.00"),
            exchange=ExchangeId.BYBIT,
        )
        filled = await adapter.submit_order(market_order)
        assert filled.status == OrderStatus.FILLED
        positions = await adapter.get_positions()
        assert len(positions) == 1
        assert positions[0].quantity == Decimal("0.10")

        # Flatten position
        closed = await adapter.flatten_positions()
        assert len(closed) == 1
        assert len(await adapter.get_positions()) == 0

        await adapter.disconnect()

    asyncio.run(_run())


def test_coinbase_adapter_lifecycle():
    async def _run():
        adapter = CoinbaseAdapter(testnet=True)
        assert await adapter.connect()
        assert adapter.is_connected
        assert adapter.exchange_id == ExchangeId.COINBASE

        # Signature check
        sig = adapter._sign(timestamp="1700000000", method="GET", request_path="/api/v3/brokerage/accounts")
        assert len(sig) == 64

        # Submit and fill market order
        order = Order(
            client_order_id="CB_TEST_1",
            symbol="BTC-USD",
            side=OrderSide.LONG,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.02"),
            price=Decimal("67490.00"),
            exchange=ExchangeId.COINBASE,
        )
        filled = await adapter.submit_order(order)
        assert filled.status == OrderStatus.FILLED

        # Balances
        bals = await adapter.get_balances()
        assert bals["USD"] > Decimal("0")

        # Flatten
        await adapter.flatten_positions()
        assert len(await adapter.get_positions()) == 0

        await adapter.disconnect()

    asyncio.run(_run())


def test_okx_adapter_lifecycle():
    async def _run():
        adapter = OKXAdapter(testnet=True)
        assert await adapter.connect()
        assert adapter.is_connected
        assert adapter.exchange_id == ExchangeId.OKX

        # Signature check
        sig = adapter._sign_v5(timestamp_iso="2026-10-20T12:00:00.000Z", method="GET", request_path="/api/v5/account/balance")
        assert len(sig) > 20

        # Submit limit order
        order = Order(
            client_order_id="OKX_TEST_1",
            symbol="BTC-USDT-SWAP",
            side=OrderSide.LONG,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.05"),
            price=Decimal("67470.00"),
            exchange=ExchangeId.OKX,
        )
        await adapter.submit_order(order)
        assert len(adapter._open_orders) == 1

        # Cancel all
        canceled = await adapter.cancel_all_orders()
        assert canceled == 1
        assert len(adapter._open_orders) == 0

        await adapter.disconnect()

    asyncio.run(_run())


def test_kucoin_adapter_lifecycle():
    async def _run():
        adapter = KucoinAdapter(testnet=True)
        assert await adapter.connect()
        assert adapter.is_connected
        assert adapter.exchange_id == ExchangeId.KUCOIN

        # Signature check
        sig = adapter._sign(timestamp_ms=1700000000000, method="GET", endpoint="/api/v1/accounts")
        assert len(sig) > 20

        # Submit market order
        order = Order(
            client_order_id="KUC_TEST_1",
            symbol="BTC-USDT",
            side=OrderSide.LONG,
            order_type=OrderType.MARKET,
            quantity=Decimal("0.01"),
            price=Decimal("67465.00"),
            exchange=ExchangeId.KUCOIN,
        )
        filled = await adapter.submit_order(order)
        assert filled.status == OrderStatus.FILLED

        # Reconcile
        audit = await adapter.reconcile()
        assert audit["healthy"] is True

        await adapter.flatten_positions()
        await adapter.disconnect()

    asyncio.run(_run())


def test_multi_exchange_gateway_8_venues():
    async def _run():
        gw = MultiExchangeGateway(testnet=True)
        assert len(gw.adapters) == 8
        await gw.start()

        # Test Smart Order Routing (SOR)
        assert gw.resolve_exchange_for_symbol("BTC/USDT") == ExchangeId.BINANCE
        assert gw.resolve_exchange_for_symbol("BYB:BTCUSDT") == ExchangeId.BYBIT
        assert gw.resolve_exchange_for_symbol("BYBIT_ETH") == ExchangeId.BYBIT
        assert gw.resolve_exchange_for_symbol("CB:BTC-USD") == ExchangeId.COINBASE
        assert gw.resolve_exchange_for_symbol("COINBASE_SOL") == ExchangeId.COINBASE
        assert gw.resolve_exchange_for_symbol("OKX:BTC-SWAP") == ExchangeId.OKX
        assert gw.resolve_exchange_for_symbol("KUC:KCS-USDT") == ExchangeId.KUCOIN
        assert gw.resolve_exchange_for_symbol("KRK:BTC/EUR") == ExchangeId.KRAKEN
        assert gw.resolve_exchange_for_symbol("XAU/USD") == ExchangeId.EXNESS
        assert gw.resolve_exchange_for_symbol("R_75") == ExchangeId.DERIV

        # Test Aggregated Capital ($10,000+ volume capacity)
        total_equity = await gw.get_total_equity_usdt()
        assert total_equity > Decimal("100000.00")  # Over $100k aggregated buying power across venues!

        # System-wide cancellation & de-risking
        canceled = await gw.cancel_all_orders()
        assert canceled == 0

        await gw.stop()

    asyncio.run(_run())
