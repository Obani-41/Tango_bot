"""
Unit & Integration Tests for Features Borrowed from QuantConnect LEAN
Verifies:
1. Standardized Alpha Insight Contract & InsightManager
2. Reality Fee Model (Binance Dual-Currency Deduction)
3. Almgren-Chriss (2005) Market Impact Slippage
4. Reality Fill Guard with Stale Data Rejection
5. Multi-Leg Position Grouping & Dutch-Book Net Margin Offset
6. Historical & Synthetic Crisis Benchmark Stress Testing
7. Embedded Local Model Context Protocol (MCP) Server
"""

import json
import pytest
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from tango.core.insights import Insight, InsightDirection, InsightType, InsightManager
from tango.backtest.reality_models import RealityFeeModel, AlmgrenChrissSlippageModel, RealityFillGuard
from tango.core.position_group import PositionGroup, PositionGroupKey, PositionLeg
from tango.backtest.crisis_benchmarks import CrisisBenchmarkRunner, CRISIS_CATALOG, CrisisRegime
from tango.api.mcp_server import TangoMCPServer


# -----------------------------------------------------------------------------
# 1. Alpha Insights Contract Tests
# -----------------------------------------------------------------------------
def test_alpha_insights_contract():
    now = datetime.now(timezone.utc)
    insight = Insight(
        symbol="BTC/USDT",
        direction=InsightDirection.UP,
        confidence=Decimal("0.85"),
        target_bps=Decimal("25.0"),
        time_horizon_ms=1000,
        source_strategy="obi_microprice_scalper",
        created_at=now,
        reference_price=Decimal("65000.00"),
    )

    assert insight.is_active(now + timedelta(milliseconds=500))
    assert not insight.is_active(now + timedelta(milliseconds=1500))

    # Evaluate positive directional move
    realized_bps = insight.evaluate_realized_return_bps(Decimal("65162.50"))  # +25 bps
    assert realized_bps > Decimal("24.0")

    # Evaluate manager registration and scoring
    manager = InsightManager()
    manager.add(insight)
    assert manager.active_count == 1
    assert manager.get_active("BTC/USDT", now + timedelta(milliseconds=200)) is not None

    manager.record_outcome(insight, Decimal("65162.50"))
    assert manager.hit_ratio == Decimal("1.0")

    # Invariant testing
    with pytest.raises(ValueError):
        Insight(
            symbol="ETH/USDT",
            direction=InsightDirection.UP,
            confidence=Decimal("1.50"),  # Invalid > 1.0
            target_bps=Decimal("10"),
            time_horizon_ms=100,
            source_strategy="test",
        )


# -----------------------------------------------------------------------------
# 2. Reality Fee Model Tests (Binance Dual-Currency Deduction)
# -----------------------------------------------------------------------------
def test_reality_fee_model_binance():
    fee_model = RealityFeeModel(
        maker_fee_rate=Decimal("0.0002"),  # 2.0 bps
        taker_fee_rate=Decimal("0.0004"),  # 4.0 bps
        base_currency="BTC",
        quote_currency="USDT",
    )

    # Buy order: fee deducted in acquired base currency (BTC)
    buy_fee = fee_model.calculate_fee(
        side="buy",
        fill_price=Decimal("60000.00"),
        quantity=Decimal("0.01"),  # 0.01 BTC
        is_maker=False,  # Taker
    )
    assert buy_fee.fee_currency == "BTC"
    assert buy_fee.fee_amount == Decimal("0.01") * Decimal("0.0004")
    assert buy_fee.effective_rate_bps == Decimal("4.0")

    # Sell order: fee deducted in received quote currency (USDT)
    sell_fee = fee_model.calculate_fee(
        side="sell",
        fill_price=Decimal("60000.00"),
        quantity=Decimal("0.01"),
        is_maker=True,  # Maker
    )
    assert sell_fee.fee_currency == "USDT"
    expected_usdt_fee = Decimal("600.00") * Decimal("0.0002")
    assert sell_fee.fee_amount == expected_usdt_fee
    assert sell_fee.effective_rate_bps == Decimal("2.0")


# -----------------------------------------------------------------------------
# 3. Almgren-Chriss Market Impact Slippage Tests
# -----------------------------------------------------------------------------
def test_almgren_chriss_slippage():
    slippage_model = AlmgrenChrissSlippageModel(min_tick_size=Decimal("0.01"))

    price = Decimal("50000.00")
    bar_vol = Decimal("100.0")

    # Small retail lot: slippage bounded by tick barrier
    small_slippage = slippage_model.calculate_slippage(
        order_quantity=Decimal("0.001"),
        expected_price=price,
        daily_or_bar_volume=bar_vol,
    )
    assert small_slippage >= Decimal("0.005")

    # Large lot consuming 10% of bar volume: market impact must be significantly higher
    large_slippage = slippage_model.calculate_slippage(
        order_quantity=Decimal("10.0"),
        expected_price=price,
        daily_or_bar_volume=bar_vol,
    )
    assert large_slippage > small_slippage


# -----------------------------------------------------------------------------
# 4. Reality Fill Guard with Stale Data Rejection
# -----------------------------------------------------------------------------
def test_reality_fill_guard_stale_data():
    now = datetime.now(timezone.utc)
    order_time = now

    # Market data is 500ms older than the order -> REJECT
    stale_quote_time = now - timedelta(milliseconds=500)
    can_fill, fill_price, reason = RealityFillGuard.validate_fill(
        order_timestamp=order_time,
        market_data_timestamp=stale_quote_time,
        order_type="market",
        side="buy",
        order_price=Decimal("100.00"),
        current_bid=Decimal("99.90"),
        current_ask=Decimal("100.10"),
        available_volume=Decimal("10.0"),
        order_quantity=Decimal("1.0"),
    )
    assert not can_fill
    assert fill_price is None
    assert reason == "REJECT_STALE_MARKET_DATA"

    # Fresh market data -> FILLS at Ask
    fresh_quote_time = now + timedelta(milliseconds=10)
    can_fill, fill_price, reason = RealityFillGuard.validate_fill(
        order_timestamp=order_time,
        market_data_timestamp=fresh_quote_time,
        order_type="market",
        side="buy",
        order_price=Decimal("100.00"),
        current_bid=Decimal("99.90"),
        current_ask=Decimal("100.10"),
        available_volume=Decimal("10.0"),
        order_quantity=Decimal("1.0"),
    )
    assert can_fill
    assert fill_price == Decimal("100.10")
    assert reason == "FILLED_MARKET"


# -----------------------------------------------------------------------------
# 5. Multi-Leg Position Grouping & Net Margin Tests
# -----------------------------------------------------------------------------
def test_position_grouping_dutch_book_margin():
    # Construct deterministic key
    key = PositionGroupKey.create(
        group_type="PREDICTION_MARKET_DUTCH_BOOK",
        legs=[("PM_NO", Decimal("1.0")), ("PM_YES", Decimal("1.0"))],
    )
    # Check deterministic ordering
    assert key.legs_key[0][0] == "PM_NO"
    assert key.legs_key[1][0] == "PM_YES"

    group = PositionGroup(key)
    # Add Dutch-book arbitrage pair: Yes bought at $0.48, No bought at $0.49
    # Total bundle cost = $0.97. Payout at resolution = $1.00.
    group.add_leg(PositionLeg(
        symbol="PM_YES",
        quantity=Decimal("30.0"),
        entry_price=Decimal("0.48"),
        unit_ratio=Decimal("1.0"),
    ))
    group.add_leg(PositionLeg(
        symbol="PM_NO",
        quantity=Decimal("30.0"),
        entry_price=Decimal("0.49"),
        unit_ratio=Decimal("1.0"),
    ))

    # Because bundle cost ($0.97) < payout ($1.00), downside risk is $0!
    # Net margin required is 0!
    net_margin = group.calculate_net_initial_margin()
    assert net_margin == Decimal("0.0")

    # Verify PnL calculation
    unrealized_pnl = group.calculate_unrealized_pnl({
        "PM_YES": Decimal("0.55"),  # +0.07 per lot * 30 = +2.10
        "PM_NO": Decimal("0.47"),   # -0.02 per lot * 30 = -0.60
    })
    assert unrealized_pnl == Decimal("1.50")


# -----------------------------------------------------------------------------
# 6. Historical Crisis Benchmark Suite Tests
# -----------------------------------------------------------------------------
def test_crisis_benchmarks():
    covid_scenario = CRISIS_CATALOG[CrisisRegime.COVID_BLACK_THURSDAY_2020]
    report = CrisisBenchmarkRunner.run_stress_test(
        scenario=covid_scenario,
        starting_capital=Decimal("30.00"),
        stop_loss_pct=Decimal("0.05"),  # 5% daily circuit breaker
    )

    assert report.survived
    assert report.ending_balance > Decimal("27.00")
    assert report.max_drawdown_pct <= Decimal("6.00")  # Circuit breaker halted losses


# -----------------------------------------------------------------------------
# 7. Local Model Context Protocol (MCP) Server Tests
# -----------------------------------------------------------------------------
def test_local_mcp_server():
    server = TangoMCPServer(db_path=":memory:")

    # 1. tools/list request
    list_req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    list_res = json.loads(server.handle_request(list_req))
    assert list_res["id"] == 1
    tool_names = [t["name"] for t in list_res["result"]["tools"]]
    assert "tango_get_system_status" in tool_names
    assert "tango_audit_risk_limits" in tool_names
    assert "tango_run_crisis_stress_test" in tool_names

    # 2. tools/call tango_get_system_status
    status_req = json.dumps({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "tango_get_system_status", "arguments": {}},
    })
    status_res = json.loads(server.handle_request(status_req))
    assert status_res["result"]["status"] == "HEALTHY"
    assert status_res["result"]["infrastructure_cost"] == "$0.00 / month"

    # 3. tools/call tango_audit_risk_limits for $30 capital
    audit_req = json.dumps({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "tango_audit_risk_limits", "arguments": {"current_balance": 30.0}},
    })
    audit_res = json.loads(server.handle_request(audit_req))
    assert audit_res["result"]["compounding_tier"] == "Micro-Compounding"
    assert audit_res["result"]["max_daily_loss_limit"] == 1.50

    # 4. Security guard: Disallow destructive SQL injection in flight recorder query
    bad_sql_req = json.dumps({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "tango_query_flight_recorder", "arguments": {"query": "DROP TABLE trades"}},
    })
    bad_res = json.loads(server.handle_request(bad_sql_req))
    assert "error" in bad_res
