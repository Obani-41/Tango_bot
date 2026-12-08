"""
Comprehensive Verification Suite for Tango Alpha & Unfair Advantage Execution Engine.
Tests:
1. LeadLagLatencyArbitrageur (Micro-momentum lead-lag tracking).
2. ToxicFlowDodger (Order book imbalance OBI adverse selection defense).
3. QueuePrioritySniper (FIFO queue priority & Post-Only maker rebate optimization).
4. CrossVenueDislocationMatrix (N x N cross-exchange crossed book detection).
5. RegulatoryCleanAlphaGuard (Self-trade prevention STP & compliant execution).
6. MultiExchangeGateway execution advantage integration.
"""

import pytest
import time
from decimal import Decimal
from tango.core.enums import ExchangeId, OrderSide, OrderType, OrderStatus
from tango.core.models import Order, OrderBook, OrderBookLevel, utc_now
from tango.pipeline.alpha_execution_advantage import (
    LeadLagLatencyArbitrageur,
    ToxicFlowDodger,
    QueuePrioritySniper,
    CrossVenueDislocationMatrix,
    RegulatoryCleanAlphaGuard,
    AlphaExecutionAdvantageEngine,
    get_alpha_execution_advantage_engine,
)
from tango.exchanges.gateway import MultiExchangeGateway


def test_lead_lag_latency_arbitrageur():
    arb = LeadLagLatencyArbitrageur(min_lead_skew_bps=2.5)
    now_ns = time.time_ns()

    # Step 1: Initial lead tick on CME Gold (GC) at 2730.00
    arb.register_lead_tick("CME:GC", Decimal("2730.00"), now_ns - int(0.1 * 1e9))

    # Step 2: Burst tick 50ms later to 2732.00 (+7.3 bps move)
    burst = arb.register_lead_tick("CME:GC", Decimal("2732.00"), now_ns)
    assert burst is not None
    assert burst["delta_bps"] > 5.0
    assert burst["direction"] == OrderSide.BUY


def test_toxic_flow_dodger():
    dodger = ToxicFlowDodger(obi_toxicity_threshold=0.60)

    # 1. Toxic Buyer Sweep Book: Huge Bid depth (100.0) vs tiny Ask depth (2.0) -> OBI ~ +0.96
    book_toxic_buy = OrderBook(
        symbol="BTC/USDT",
        exchange=ExchangeId.BINANCE,
        bids=[OrderBookLevel(price=Decimal("67000.00"), quantity=Decimal("100.0"))],
        asks=[OrderBookLevel(price=Decimal("67001.00"), quantity=Decimal("2.0"))],
        timestamp=utc_now(),
    )

    # Resting seller (ASK) should dodge because buyers are about to sweep the ask!
    is_toxic, score, reason = dodger.evaluate_adverse_selection(book_toxic_buy, resting_side=OrderSide.SELL)
    assert is_toxic is True
    assert score > 0.60
    assert "DODGE" in reason.upper()

    # Resting buyer (BID) is safe in this scenario
    is_toxic_bid, _, _ = dodger.evaluate_adverse_selection(book_toxic_buy, resting_side=OrderSide.BUY)
    assert is_toxic_bid is False

    # 2. Balanced Book (OBI ~ 0.0) -> No toxicity
    book_balanced = OrderBook(
        symbol="BTC/USDT",
        exchange=ExchangeId.BINANCE,
        bids=[OrderBookLevel(price=Decimal("67000.00"), quantity=Decimal("50.0"))],
        asks=[OrderBookLevel(price=Decimal("67001.00"), quantity=Decimal("50.0"))],
        timestamp=utc_now(),
    )
    is_toxic_bal, _, _ = dodger.evaluate_adverse_selection(book_balanced, resting_side=OrderSide.SELL)
    assert is_toxic_bal is False


def test_queue_priority_sniper():
    sniper = QueuePrioritySniper()

    # Wide spread book: 67000.00 Bid, 67005.00 Ask ($5 spread, tick size = $0.25)
    book_wide = OrderBook(
        symbol="CME:ES",
        exchange=ExchangeId.US_DERIVATIVES,
        bids=[OrderBookLevel(price=Decimal("5850.00"), quantity=Decimal("15.0"))],
        asks=[OrderBookLevel(price=Decimal("5855.00"), quantity=Decimal("10.0"))],
        timestamp=utc_now(),
    )

    opt_bid = sniper.calculate_optimal_passive_price(book_wide, OrderSide.BUY, tick_size=Decimal("0.25"))
    # Priority sniper steps 1 tick inside to get top of queue!
    assert opt_bid == Decimal("5850.25")

    # Tight 1-tick spread: 5850.00 Bid, 5850.25 Ask
    book_tight = OrderBook(
        symbol="CME:ES",
        exchange=ExchangeId.US_DERIVATIVES,
        bids=[OrderBookLevel(price=Decimal("5850.00"), quantity=Decimal("15.0"))],
        asks=[OrderBookLevel(price=Decimal("5850.25"), quantity=Decimal("10.0"))],
        timestamp=utc_now(),
    )
    # Cannot step inside without crossing; stays at 5850.00
    opt_tight = sniper.calculate_optimal_passive_price(book_tight, OrderSide.BUY, tick_size=Decimal("0.25"))
    assert opt_tight == Decimal("5850.00")


def test_cross_venue_dislocation_matrix():
    matrix = CrossVenueDislocationMatrix(min_net_profit_bps=3.0)

    # Venue 1: Binance BTC/USDT (Bid: 67160.00, Ask: 67165.00)
    book_binance = OrderBook(
        symbol="BTC/USDT",
        exchange=ExchangeId.BINANCE,
        bids=[OrderBookLevel(price=Decimal("67160.00"), quantity=Decimal("2.5"))],
        asks=[OrderBookLevel(price=Decimal("67165.00"), quantity=Decimal("2.0"))],
        timestamp=utc_now(),
    )

    # Venue 2: Kraken BTC/USDT (Bid: 67060.00, Ask: 67080.00)
    # Notice: Binance Bid ($67,160) > Kraken Ask ($67,080) by $80 (~11.9 bps gross spread, 6.9 bps net)
    book_kraken = OrderBook(
        symbol="BTC/USDT",
        exchange=ExchangeId.KRAKEN,
        bids=[OrderBookLevel(price=Decimal("67060.00"), quantity=Decimal("3.0"))],
        asks=[OrderBookLevel(price=Decimal("67080.00"), quantity=Decimal("1.5"))],
        timestamp=utc_now(),
    )

    matrix.update_book(book_binance)
    opps = matrix.update_book(book_kraken)

    assert len(opps) >= 1
    best_opp = opps[0]
    assert best_opp.advantage_type == "CROSS_DISLOCATION"
    assert best_opp.target_exchange == ExchangeId.KRAKEN  # Buy on Kraken
    assert best_opp.side == OrderSide.BUY
    assert best_opp.hedge_exchange == ExchangeId.BINANCE   # Sell on Binance
    assert best_opp.confidence == 0.99


def test_regulatory_clean_alpha_guard():
    guard = RegulatoryCleanAlphaGuard()

    # Test Self-Trade Prevention (STP)
    price = Decimal("67000.00")
    guard.register_open_order(ExchangeId.BINANCE, "BTC/USDT", price, "CLIENT_ORD_1")

    # Attempting to submit another order at the exact same price on same venue
    is_ok, reason = guard.validate_compliance(ExchangeId.BINANCE, "BTC/USDT", OrderSide.BUY, price)
    assert is_ok is False
    assert "Self-Trade Prevention" in reason

    # Different price is allowed
    is_ok2, _ = guard.validate_compliance(ExchangeId.BINANCE, "BTC/USDT", OrderSide.BUY, Decimal("66995.00"))
    assert is_ok2 is True

    # Different exchange is allowed
    is_ok3, _ = guard.validate_compliance(ExchangeId.KRAKEN, "BTC/USDT", OrderSide.BUY, price)
    assert is_ok3 is True


@pytest.mark.anyio
async def test_gateway_advantage_engine_integration():
    gw = MultiExchangeGateway(testnet=True)

    book = OrderBook(
        symbol="BTC/USDT",
        exchange=ExchangeId.BINANCE,
        bids=[OrderBookLevel(price=Decimal("67000.00"), quantity=Decimal("1.0"))],
        asks=[OrderBookLevel(price=Decimal("67050.00"), quantity=Decimal("1.0"))],
        timestamp=utc_now(),
    )

    # 1. Test advantage opportunity sweep
    opps = gw.evaluate_execution_advantage(book)
    assert isinstance(opps, list)
    assert len(opps) >= 1

    # 2. Test toxic flow detection
    is_toxic, score, reason = gw.check_toxic_flow(book, OrderSide.BUY)
    assert isinstance(is_toxic, bool)

    # 3. Test compliant order submission
    order = Order(
        client_order_id="COMPLIANT_01",
        symbol="BTC/USDT",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        price=Decimal("66500.00"),
        quantity=Decimal("0.05"),
        exchange=ExchangeId.BINANCE,
    )
    res = await gw.submit_order(order)
    assert res.exchange_order_id is not None
