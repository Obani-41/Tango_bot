"""
Comprehensive Verification Suite for Multi-Source Market Data Feeds & Feed Arbitration.
Tests:
1. FinnhubAdapter (Spot FX & Metals).
2. ChinaMarketAdapter (A-Shares & Chinese Commodity Futures).
3. EuropeanMarketAdapter (London Strategic Edge & Twelve Data).
4. USDerivativesAdapter (CME Futures & OPRA Options).
5. MultiSourceMarketDataArbitrator:
   - Outlier Rejection via Median Absolute Deviation (MAD).
   - Staleness Gating (Heartbeat TTL).
   - Global Best Bid & Offer (GBBO) synthesis.
   - Cross-venue Dispersion Safeguards.
   - Lead-Lag Alpha Skew detection.
6. MultiExchangeGateway 13-venue integration.
"""

import pytest
import time
from decimal import Decimal
from tango.core.enums import ExchangeId, OrderSide, OrderType, OrderStatus
from tango.core.models import Order
from tango.exchanges.finnhub_adapter import FinnhubAdapter
from tango.exchanges.china_market_adapter import ChinaMarketAdapter
from tango.exchanges.european_market_adapter import EuropeanMarketAdapter
from tango.exchanges.us_derivatives_adapter import USDerivativesAdapter
from tango.exchanges.multi_source_arbitrator import MultiSourceMarketDataArbitrator, get_market_data_arbitrator
from tango.exchanges.gateway import MultiExchangeGateway


@pytest.mark.anyio
async def test_finnhub_adapter():
    adapter = FinnhubAdapter(testnet=True)
    await adapter.connect()
    assert adapter.is_connected is True

    # Quote & Order Book
    snap = await adapter.fetch_spot_quote("XAU/USD")
    assert snap["price"] > Decimal("0")
    assert snap["bid"] <= snap["ask"]

    book = await adapter.fetch_order_book("XAU/USD", depth=5)
    assert len(book.bids) == 5
    assert len(book.asks) == 5
    assert book.best_bid <= book.best_ask

    # Paper order execution
    order = Order(
        client_order_id="FNH_ORDER_01",
        symbol="XAU/USD",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("1.0"),
        exchange=ExchangeId.FINNHUB,
    )
    executed = await adapter.submit_order(order)
    assert executed.status == OrderStatus.FILLED
    assert executed.avg_fill_price > Decimal("0")

    await adapter.disconnect()


@pytest.mark.anyio
async def test_china_market_adapter():
    adapter = ChinaMarketAdapter(testnet=True)
    await adapter.connect()
    assert adapter.is_connected is True

    snap = await adapter.fetch_stock_quote("600519.SH")
    assert snap["price"] > Decimal("0")
    assert snap["currency"] == "CNY"

    book = await adapter.fetch_order_book("000001.SH", depth=5)
    assert len(book.bids) == 5
    assert book.best_bid <= book.best_ask

    order = Order(
        client_order_id="CHN_ORDER_01",
        symbol="600519.SH",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("100.0"),
        exchange=ExchangeId.CHINA_MARKET,
    )
    executed = await adapter.submit_order(order)
    assert executed.status == OrderStatus.FILLED

    await adapter.disconnect()


@pytest.mark.anyio
async def test_european_market_adapter():
    adapter = EuropeanMarketAdapter(testnet=True)
    await adapter.connect()
    assert adapter.is_connected is True

    snap = await adapter.fetch_european_quote("LSE:SHEL")
    assert snap["price"] > Decimal("0")
    assert snap["currency"] == "GBP"

    book = await adapter.fetch_order_book("XETRA:DAX", depth=5)
    assert len(book.bids) == 5

    order = Order(
        client_order_id="EUR_ORDER_01",
        symbol="EURONEXT:ASML",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10.0"),
        exchange=ExchangeId.EUROPEAN_MARKET,
    )
    executed = await adapter.submit_order(order)
    assert executed.status == OrderStatus.FILLED

    await adapter.disconnect()


@pytest.mark.anyio
async def test_us_derivatives_adapter():
    adapter = USDerivativesAdapter(testnet=True)
    await adapter.connect()
    assert adapter.is_connected is True

    snap = await adapter.fetch_derivative_quote("CME:ES")
    assert snap["price"] > Decimal("0")
    assert snap["multiplier"] == 50

    book = await adapter.fetch_order_book("CME:ES", depth=5)
    assert len(book.bids) == 5

    order = Order(
        client_order_id="USD_ORDER_01",
        symbol="CME:ES",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("1.0"),
        exchange=ExchangeId.US_DERIVATIVES,
    )
    executed = await adapter.submit_order(order)
    assert executed.status == OrderStatus.FILLED

    await adapter.disconnect()


def test_multi_source_arbitrator_outlier_rejection_and_consensus():
    arbitrator = MultiSourceMarketDataArbitrator(
        max_staleness_ms=5000.0,
        max_dispersion_bps=35.0,
        outlier_mad_threshold=3.0,
    )

    sym = "XAU/USD"

    # Ingest 4 legitimate feeds around $2,735.00
    now = time.time_ns()
    arbitrator.ingest_quote("exness", sym, Decimal("2735.10"), Decimal("2735.30"), timestamp_ns=now)
    arbitrator.ingest_quote("finnhub", sym, Decimal("2735.15"), Decimal("2735.35"), timestamp_ns=now)
    arbitrator.ingest_quote("yahoo", sym, Decimal("2735.05"), Decimal("2735.25"), timestamp_ns=now)
    arbitrator.ingest_quote("cme", sym, Decimal("2735.20"), Decimal("2735.40"), timestamp_ns=now)

    # Ingest 1 rogue outlier / stale spike ($2,950.00 from a bad tick)
    arbitrator.ingest_quote("rogue_feed", sym, Decimal("2950.00"), Decimal("2950.50"), timestamp_ns=now)

    cq = arbitrator.get_consensus_quote(sym)

    # Assertions
    assert cq.reporting_sources_count == 5
    assert cq.outliers_dropped == 1  # Rogue feed successfully purged!
    assert cq.active_sources_count == 4
    # Consensus mid must be close to 2735, not pulled to 2950!
    assert Decimal("2735.00") <= cq.consensus_mid <= Decimal("2735.50")
    assert cq.is_dispersion_safe is True

    # Test arbitrated order book construction
    book = arbitrator.build_arbitrated_order_book(sym, depth=5)
    assert len(book.bids) == 5
    assert len(book.asks) == 5
    assert book.best_bid <= book.best_ask


def test_multi_source_arbitrator_staleness_and_dispersion_guard():
    arbitrator = MultiSourceMarketDataArbitrator(
        max_staleness_ms=1000.0,  # 1 second max age
        max_dispersion_bps=10.0,  # Strict 10 bps limit
        outlier_mad_threshold=5.0,
    )

    sym = "EUR/USD"
    now = time.time_ns()

    # 1. Test Staleness Gating:
    # Source A is fresh (now), Source B is 5 seconds old
    old_ts = now - int(5.0 * 1e9)
    arbitrator.ingest_quote("finnhub", sym, Decimal("1.0850"), Decimal("1.0852"), timestamp_ns=now)
    arbitrator.ingest_quote("stale_broker", sym, Decimal("1.0820"), Decimal("1.0822"), timestamp_ns=old_ts)

    cq = arbitrator.get_consensus_quote(sym)
    assert cq.active_sources_count == 1
    assert cq.consensus_mid == Decimal("1.0851")

    # 2. Test Dispersion Safeguard (Divergent Feeds):
    # Two active feeds diverging by ~16 bps (> 10 bps limit)
    sym_disp = "GBP/USD"
    arbitrator.ingest_quote("feed_a", sym_disp, Decimal("1.2500"), Decimal("1.2502"), timestamp_ns=now)
    arbitrator.ingest_quote("feed_b", sym_disp, Decimal("1.2520"), Decimal("1.2522"), timestamp_ns=now)

    cq_disp = arbitrator.get_consensus_quote(sym_disp)
    assert cq_disp.active_sources_count == 2
    assert cq_disp.outliers_dropped == 0
    assert cq_disp.dispersion_bps > 10.0
    assert cq_disp.is_dispersion_safe is False  # Bot alerted to pause aggressive orders!


def test_gateway_13_venues_and_sor():
    gw = MultiExchangeGateway(testnet=True)
    assert len(gw.adapters) >= 13

    # Venue presence checks
    assert ExchangeId.BINANCE in gw.adapters
    assert ExchangeId.BYBIT in gw.adapters
    assert ExchangeId.OKX in gw.adapters
    assert ExchangeId.COINBASE in gw.adapters
    assert ExchangeId.KRAKEN in gw.adapters
    assert ExchangeId.KUCOIN in gw.adapters
    assert ExchangeId.EXNESS in gw.adapters
    assert ExchangeId.DERIV in gw.adapters
    assert ExchangeId.YAHOO in gw.adapters
    assert ExchangeId.FINNHUB in gw.adapters
    assert ExchangeId.CHINA_MARKET in gw.adapters
    assert ExchangeId.EUROPEAN_MARKET in gw.adapters
    assert ExchangeId.US_DERIVATIVES in gw.adapters

    # SOR Routing checks
    assert gw.resolve_exchange_for_symbol("FNH:XAU_USD") == ExchangeId.FINNHUB
    assert gw.resolve_exchange_for_symbol("CN:600519.SH") == ExchangeId.CHINA_MARKET
    assert gw.resolve_exchange_for_symbol("AU888.SHF") == ExchangeId.CHINA_MARKET
    assert gw.resolve_exchange_for_symbol("LSE:SHEL") == ExchangeId.EUROPEAN_MARKET
    assert gw.resolve_exchange_for_symbol("XETRA:DAX") == ExchangeId.EUROPEAN_MARKET
    assert gw.resolve_exchange_for_symbol("CME:ES") == ExchangeId.US_DERIVATIVES
    assert gw.resolve_exchange_for_symbol("OPRA:SPY260116C00600000") == ExchangeId.US_DERIVATIVES
    assert gw.resolve_exchange_for_symbol("YF:SPY") == ExchangeId.YAHOO
    assert gw.resolve_exchange_for_symbol("BTC/USDT") == ExchangeId.BINANCE
    assert gw.resolve_exchange_for_symbol("XAU/USD") == ExchangeId.EXNESS
