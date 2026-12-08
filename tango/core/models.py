"""
Core Data Models for Tango Scalping System.
Monetary values and quantities are typed with high precision arithmetic.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Any
import uuid

from tango.core.enums import (
    OrderSide,
    OrderType,
    OrderStatus,
    ExecutionMode,
    LifecycleState,
    RegimeType,
    CapitalState,
    RiskDecisionType,
    ExchangeId,
    AssetClass,
    StrategyArchetype,
)
from tango.core.fast_core import calc_micro_price, calc_order_book_imbalance


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(slots=True, frozen=True)
class Bar:
    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    trades_count: int = 0
    quote_volume: Decimal = Decimal("0")

    @property
    def range(self) -> Decimal:
        return self.high - self.low

    @property
    def is_bullish(self) -> bool:
        return self.close > self.open


@dataclass(slots=True, frozen=True)
class Tick:
    symbol: str
    timestamp: datetime
    bid: Decimal
    ask: Decimal
    last: Decimal
    bid_size: Decimal = Decimal("1.0")
    ask_size: Decimal = Decimal("1.0")
    exchange: ExchangeId = ExchangeId.BINANCE

    @property
    def mid_price(self) -> Decimal:
        return (self.bid + self.ask) / Decimal("2")

    @property
    def spread(self) -> Decimal:
        return self.ask - self.bid

    @property
    def spread_bps(self) -> Decimal:
        mid = self.mid_price
        if mid == 0:
            return Decimal("0")
        return (self.spread / mid) * Decimal("10000")


@dataclass(slots=True)
class OrderBookLevel:
    price: Decimal
    quantity: Decimal


@dataclass(slots=True)
class OrderBook:
    symbol: str
    timestamp: datetime
    bids: List[OrderBookLevel]  # Sorted desc by price
    asks: List[OrderBookLevel]  # Sorted asc by price
    exchange: ExchangeId = ExchangeId.BINANCE

    @property
    def best_bid(self) -> Optional[Decimal]:
        return self.bids[0].price if self.bids else None

    @property
    def best_ask(self) -> Optional[Decimal]:
        return self.asks[0].price if self.asks else None

    @property
    def mid_price(self) -> Optional[Decimal]:
        if self.best_bid and self.best_ask:
            return (self.best_bid + self.best_ask) / Decimal("2")
        return None

    @property
    def spread(self) -> Optional[Decimal]:
        if self.best_bid and self.best_ask:
            return self.best_ask - self.best_bid
        return None

    @property
    def is_crossed(self) -> bool:
        """Returns True if best_bid >= best_ask (crossed book anomaly)."""
        if self.best_bid is not None and self.best_ask is not None:
            return self.best_bid >= self.best_ask
        return False

    def micro_price(self) -> Optional[Decimal]:
        """
        Calculates queue-weighted micro-price using C++ fast engine:
        P_micro = (Q_bid * P_ask + Q_ask * P_bid) / (Q_bid + Q_ask)
        Gives an instantaneous directional edge for ultra-fast scalping.
        """
        if not self.bids or not self.asks:
            return self.mid_price
        p_bid = float(self.bids[0].price)
        q_bid = float(self.bids[0].quantity)
        p_ask = float(self.asks[0].price)
        q_ask = float(self.asks[0].quantity)
        res = calc_micro_price(p_bid, q_bid, p_ask, q_ask)
        return Decimal(str(round(res, 8)))

    def order_book_imbalance(self, depth: int = 5) -> Decimal:
        """
        Order Book Imbalance (OBI) across top K levels using C++ fast engine:
        OBI = (Sum(Q_bids) - Sum(Q_asks)) / (Sum(Q_bids) + Sum(Q_asks))
        Range: [-1.0 (extreme sell pressure), +1.0 (extreme buy pressure)]
        """
        top_bids = self.bids[:depth]
        top_asks = self.asks[:depth]
        if not top_bids or not top_asks:
            return Decimal("0")
        bids_f = [float(lvl.quantity) for lvl in top_bids]
        asks_f = [float(lvl.quantity) for lvl in top_asks]
        res = calc_order_book_imbalance(bids_f, asks_f, depth)
        return Decimal(str(round(res, 8)))


@dataclass(slots=True)
class Signal:
    strategy_id: str
    symbol: str
    side: OrderSide
    desired_quantity: Decimal
    confidence: float  # 0.0 to 1.0
    exchange: ExchangeId = ExchangeId.BINANCE
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[Decimal] = None
    stop_loss: Optional[Decimal] = None
    take_profit: Optional[Decimal] = None
    time_in_force: str = "GTC"
    generated_at: datetime = field(default_factory=utc_now)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RiskDecision:
    decision: RiskDecisionType
    approved_quantity: Decimal
    original_quantity: Decimal
    reason: str
    multiplier_applied: Decimal = Decimal("1.0")
    stop_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    evaluated_at: datetime = field(default_factory=utc_now)


@dataclass(slots=True)
class Order:
    client_order_id: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    exchange: ExchangeId = ExchangeId.BINANCE
    exchange_order_id: Optional[str] = None
    price: Optional[Decimal] = None
    stop_price: Optional[Decimal] = None
    status: OrderStatus = OrderStatus.PENDING_CREATE
    filled_quantity: Decimal = Decimal("0")
    avg_fill_price: Optional[Decimal] = None
    strategy_id: Optional[str] = None
    mode: ExecutionMode = ExecutionMode.PAPER
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def is_active(self) -> bool:
        return self.status in (OrderStatus.PENDING_CREATE, OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED)

    @property
    def remaining_quantity(self) -> Decimal:
        return self.quantity - self.filled_quantity

    def update_status(
        self,
        new_status: OrderStatus,
        filled_qty: Optional[Decimal] = None,
        fill_price: Optional[Decimal] = None,
    ) -> bool:
        """
        Monotonic state machine transition protection.
        Terminal states (FILLED, CANCELED, REJECTED, FAILED) can never transition back to OPEN or PENDING_CREATE.
        Returns True if transitioned, False if rejected as stale out-of-order execution report.
        """
        terminal_statuses = (OrderStatus.FILLED, OrderStatus.CANCELED, OrderStatus.REJECTED, OrderStatus.FAILED)
        if self.status in terminal_statuses:
            return False

        self.status = new_status
        if filled_qty is not None and filled_qty > self.filled_quantity:
            self.filled_quantity = filled_qty
        if fill_price is not None:
            self.avg_fill_price = fill_price
        self.updated_at = utc_now()
        return True


@dataclass(slots=True)
class Fill:
    fill_id: str
    client_order_id: str
    symbol: str
    side: OrderSide
    fill_quantity: Decimal
    fill_price: Decimal
    exchange: ExchangeId
    exchange_order_id: Optional[str] = None
    fee: Decimal = Decimal("0")
    fee_asset: str = "USDT"
    filled_at: datetime = field(default_factory=utc_now)


@dataclass(slots=True)
class Position:
    symbol: str
    exchange: ExchangeId
    side: OrderSide
    quantity: Decimal
    entry_price: Decimal
    current_price: Decimal
    leverage: Decimal = Decimal("1.0")
    realized_pnl: Decimal = Decimal("0")
    strategy_id: Optional[str] = None
    opened_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def unrealized_pnl(self) -> Decimal:
        if self.side in (OrderSide.LONG, OrderSide.BUY):
            return (self.current_price - self.entry_price) * self.quantity * self.leverage
        elif self.side in (OrderSide.SHORT, OrderSide.SELL):
            return (self.entry_price - self.current_price) * self.quantity * self.leverage
        return Decimal("0")

    @property
    def pnl_percentage(self) -> Decimal:
        notional = self.entry_price * self.quantity
        if notional == Decimal("0"):
            return Decimal("0")
        return (self.unrealized_pnl / notional) * Decimal("100")


@dataclass
class Portfolio:
    cash_balances: Dict[str, Decimal] = field(default_factory=lambda: {"USDT": Decimal("10000.00")})
    positions: Dict[str, Position] = field(default_factory=dict)  # key: symbol:exchange
    total_realized_pnl: Decimal = Decimal("0")
    margin_used: Decimal = Decimal("0")
    open_position_count: int = 0
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def total_unrealized_pnl(self) -> Decimal:
        return sum((p.unrealized_pnl for p in self.positions.values()), Decimal("0"))

    @property
    def total_equity_usdt(self) -> Decimal:
        usdt_cash = self.cash_balances.get("USDT", Decimal("0"))
        return usdt_cash + self.total_realized_pnl + self.total_unrealized_pnl

    @property
    def total_equity_ugx(self) -> Decimal:
        """Converts total equity to Ugandan Shillings at standard 3,700 UGX/USD rate."""
        return self.total_equity_usdt * Decimal("3700.0")

    @property
    def total_realized_pnl_ugx(self) -> Decimal:
        """Converts realized PnL to Ugandan Shillings."""
        return self.total_realized_pnl * Decimal("3700.0")


@dataclass
class CapitalAllocation:
    strategy_id: Optional[str]  # None = portfolio-wide
    state: CapitalState = CapitalState.NORMAL
    size_multiplier: Decimal = Decimal("1.0")
    triggering_loss: Optional[Decimal] = None
    recovered_profit: Decimal = Decimal("0")
    recovery_target: Optional[Decimal] = None
    entered_state_at: datetime = field(default_factory=utc_now)


@dataclass
class StrategyConfidence:
    strategy_id: str
    alpha: Decimal = Decimal("1.0")  # Prior wins
    beta: Decimal = Decimal("1.0")   # Prior losses
    trade_count: int = 0
    win_count: int = 0
    loss_count: int = 0
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def expected_win_rate(self) -> float:
        """Beta-Bernoulli mean: alpha / (alpha + beta)"""
        a = float(self.alpha)
        b = float(self.beta)
        return a / (a + b)


@dataclass
class ExchangeCredentials:
    exchange_id: ExchangeId
    api_key: str
    api_secret: str
    passphrase: Optional[str] = None
    account_id: Optional[str] = None
    testnet: bool = True
    is_active: bool = True
    rate_limit_per_min: int = 1200
