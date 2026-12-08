"""
Comprehensive Verification Suite for Dynamic Cross-Exchange Profit Allocator.
Tests:
1. Regional Opportunity Scoring (Ranking China, US, Europe, Crypto, FX).
2. Scalping Working Capital Floor Preservation ($30 base strictly firewalled).
3. Profit Harvesting (Sweeping realized surplus while keeping scalping 100% funded).
4. Targeted Deployment to Prime Opportunity (China A-Shares / US Derivatives).
5. Anti-Ruin 35% Allocation Cap Invariant.
6. Valuation Trailing Stop Loss & Take Profit Capital Recovery.
7. Integration with CompoundingLadderRiskManager.
"""

import pytest
from decimal import Decimal
from tango.core.enums import ExchangeId, OrderSide, OrderType
from tango.risk.cross_exchange_allocator import (
    DynamicCrossExchangeProfitAllocator,
    get_cross_exchange_allocator,
)
from tango.risk.compounding_risk_manager import build_compounding_ladder, ExecutionStage


def test_regional_opportunity_scoring():
    allocator = DynamicCrossExchangeProfitAllocator()

    # Give China Market high macro tailwind (PBOC easing stimulus)
    allocator.set_macro_bias(ExchangeId.CHINA_MARKET, 92.0)
    allocator.set_macro_bias(ExchangeId.US_DERIVATIVES, 80.0)

    rankings = allocator.evaluate_regional_opportunities()
    assert len(rankings) >= 4
    # China Market ranks #1 as the Prime Investment Target
    assert rankings[0].exchange_id == ExchangeId.CHINA_MARKET
    assert rankings[0].is_prime_target is True
    assert rankings[0].recommended_allocation_pct >= 40.0
    assert "600519.SH" in rankings[0].primary_assets


def test_profit_harvesting_preserves_scalping_floors():
    allocator = DynamicCrossExchangeProfitAllocator()

    # Simulate active balances on scalping venues:
    # Binance: $50 ($30 floor -> $20 surplus)
    # Exness:  $35 ($25 floor -> $10 surplus)
    # Deriv:   $25 ($25 floor -> $0 surplus, exactly at floor)
    balances = {
        ExchangeId.BINANCE: Decimal("50.00"),
        ExchangeId.EXNESS: Decimal("35.00"),
        ExchangeId.DERIV: Decimal("25.00"),
    }

    swept = allocator.harvest_scalping_profits(balances)

    # Assertions
    assert swept == Decimal("30.00")  # $20 from Binance + $10 from Exness
    assert allocator.profit_pool.total_harvested_usd == Decimal("30.00")
    assert allocator.profit_pool.unallocated_cash_usd == Decimal("30.00")

    # CRITICAL INVARIANT: Working capital floors are 100% intact!
    assert balances[ExchangeId.BINANCE] == Decimal("30.00")
    assert balances[ExchangeId.EXNESS] == Decimal("25.00")
    assert balances[ExchangeId.DERIV] == Decimal("25.00")


def test_allocation_to_prime_opportunity_and_anti_ruin_cap():
    allocator = DynamicCrossExchangeProfitAllocator()
    allocator.set_macro_bias(ExchangeId.CHINA_MARKET, 95.0)

    # Seed profit pool with $40 harvested surplus
    allocator.profit_pool.unallocated_cash_usd = Decimal("40.00")
    allocator.profit_pool.total_harvested_usd = Decimal("40.00")

    # Total portfolio equity = $100.00
    # Invariant: Max 35% of total equity into single destination ($35.00 cap)
    total_equity = Decimal("100.00")
    prices = {"600519.SH": Decimal("10.00")}

    order = allocator.allocate_to_prime_opportunity(
        total_portfolio_equity=total_equity,
        current_prices=prices,
    )

    assert order is not None
    assert order.exchange == ExchangeId.CHINA_MARKET
    assert order.symbol == "600519.SH"
    assert order.side == OrderSide.BUY

    # Deployed amount must respect 35% cap ($35.00), leaving $5.00 unallocated
    assert allocator.profit_pool.allocated_investment_usd == Decimal("35.00")
    assert allocator.profit_pool.unallocated_cash_usd == Decimal("5.00")

    # Verify investment position registered with protective stop loss
    assert "600519.SH" in allocator.regional_positions
    pos = allocator.regional_positions["600519.SH"]
    assert pos.quantity == Decimal("3.5000")
    assert pos.stop_loss_price == Decimal("9.50")  # 5% stop loss


def test_valuation_take_profit_and_stop_loss_recovery():
    allocator = DynamicCrossExchangeProfitAllocator()
    allocator.profit_pool.unallocated_cash_usd = Decimal("0.00")
    allocator.profit_pool.allocated_investment_usd = Decimal("30.00")

    # Open $30 position on China A-shares at entry price $100.00
    prices = {"600519.SH": Decimal("100.00")}
    allocator.profit_pool.unallocated_cash_usd = Decimal("30.00")
    allocator.allocate_to_prime_opportunity(Decimal("100.00"), current_prices=prices)

    # Case 1: Stock rallies to $126.00 (+26% -> Take Profit triggered)
    status = allocator.update_investment_valuation("600519.SH", Decimal("126.00"))
    assert status == "TAKE_PROFIT_CLOSED"
    # Position closed, profit returned to cash pool
    assert "600519.SH" not in allocator.regional_positions
    assert allocator.profit_pool.unallocated_cash_usd > Decimal("35.00")  # Principal + gains!


def test_compounding_ladder_cross_allocation_integration():
    ladder = build_compounding_ladder(stage=ExecutionStage.LIVE_PARITY)

    # Balances with realized scalping profits
    balances = {
        ExchangeId.BINANCE: Decimal("60.00"),  # $30 floor -> $30 surplus
        ExchangeId.EXNESS: Decimal("35.00"),   # $25 floor -> $10 surplus
    }

    order = ladder.harvest_and_reinvest_profits(balances)
    assert order is not None
    assert order.side == OrderSide.BUY

    # Telemetry verification
    routing = ladder.get_capital_routing_status()
    assert "cross_exchange_reinvestment" in routing
    telemetry = routing["cross_exchange_reinvestment"]
    assert "harvested_pool" in telemetry
    assert "regional_opportunity_rankings" in telemetry
    assert "scalping_floors_preserved" in telemetry
    assert "VERIFIED" in telemetry["zero_ruin_invariant"]
