"""Unit tests for RouteDispatcher & StateStore (Upgrade Package 6)."""

import pytest
from tango.pipeline.route_dispatcher import RouteDispatcher, StateStore, TickerState


def test_state_store_ticker():
    store = StateStore()
    ticker = store.update_book("binance", "BTC/USDT", 50000.0, 50001.0, 1.5, 2.0)
    assert ticker.mid_price == 50000.5
    assert pytest.approx(ticker.spread_bps, rel=1e-3) == 0.19999

    store.set_position("binance", "BTC/USDT", 0.005)
    assert store.get_position("binance", "BTC/USDT") == 0.005


def test_route_dispatcher_registration_and_validation():
    dispatcher = RouteDispatcher(account_balance=30.0)

    # Route 1: 50% allocation ($15.00)
    dispatcher.register_route(
        route_id="r1",
        exchange="binance",
        symbol="BTC/USDT",
        timeframe="1m",
        strategy_name="ObiScalper",
        allocation_weight=0.50,
    )

    # Route 2: 30% allocation ($9.00)
    dispatcher.register_route(
        route_id="r2",
        exchange="binance",
        symbol="ETH/USDT",
        timeframe="1m",
        strategy_name="SmartDCA",
        allocation_weight=0.30,
    )

    valid, msg = dispatcher.validate_allocations()
    assert valid is True

    # Route 3: 30% allocation (total becomes 110% -> invalid)
    dispatcher.register_route(
        route_id="r3",
        exchange="binance",
        symbol="SOL/USDT",
        timeframe="1m",
        strategy_name="GridScalper",
        allocation_weight=0.30,
    )
    valid, msg = dispatcher.validate_allocations()
    assert valid is False
    assert "exceeds 1.0" in msg


def test_route_dispatcher_min_notional_rejection():
    # If account is $30, a 10% allocation is $3.00, which is below Binance $5.00 min notional
    dispatcher = RouteDispatcher(account_balance=30.0)
    dispatcher.register_route(
        route_id="r_tiny",
        exchange="binance",
        symbol="BTC/USDT",
        timeframe="1m",
        strategy_name="TinyStrategy",
        allocation_weight=0.10,
    )
    valid, msg = dispatcher.validate_allocations()
    assert valid is False
    assert "below exchange min notional $5.00" in msg


def test_route_dispatcher_tick_dispatch():
    dispatcher = RouteDispatcher(account_balance=50.0)
    received = []

    def callback(ticker: TickerState, route):
        received.append((ticker.symbol, ticker.mid_price, route.strategy_name))

    dispatcher.register_route(
        route_id="r_btc",
        exchange="binance",
        symbol="BTC/USDT",
        timeframe="1m",
        strategy_name="ObiScalper",
        allocation_weight=0.40,
        listener=callback,
    )

    count = dispatcher.dispatch_tick("binance", "BTC/USDT", 60000.0, 60002.0, 1.0, 1.0)
    assert count == 1
    assert len(received) == 1
    assert received[0] == ("BTC/USDT", 60001.0, "ObiScalper")
