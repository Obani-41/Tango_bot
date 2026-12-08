"""
Core Typed Events for Tango Event Bus.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Dict, Any
import uuid

from tango.core.models import (
    Bar,
    Tick,
    OrderBook,
    Signal,
    RiskDecision,
    Order,
    Fill,
    Position,
    utc_now,
)
from tango.core.enums import RegimeType, CapitalState, ExchangeId


@dataclass(frozen=True)
class Event:
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class MarketDataEvent(Event):
    symbol: str = ""
    exchange: ExchangeId = ExchangeId.BINANCE
    tick: Optional[Tick] = None
    bar: Optional[Bar] = None
    order_book: Optional[OrderBook] = None


@dataclass(frozen=True)
class SignalEvent(Event):
    signal: Optional[Signal] = None


@dataclass(frozen=True)
class RiskEvent(Event):
    signal: Optional[Signal] = None
    decision: Optional[RiskDecision] = None
    strategy_id: Optional[str] = None
    symbol: Optional[str] = None


@dataclass(frozen=True)
class OrderEvent(Event):
    order: Optional[Order] = None


@dataclass(frozen=True)
class FillEvent(Event):
    fill: Optional[Fill] = None


@dataclass(frozen=True)
class PositionUpdateEvent(Event):
    position: Optional[Position] = None


@dataclass(frozen=True)
class RegimeChangeEvent(Event):
    symbol: str = ""
    old_regime: Optional[RegimeType] = None
    new_regime: Optional[RegimeType] = None


@dataclass(frozen=True)
class CapitalStateChangeEvent(Event):
    strategy_id: Optional[str] = None  # None = portfolio wide
    old_state: Optional[CapitalState] = None
    new_state: Optional[CapitalState] = None
    multiplier: float = 1.0
    reason: str = ""


@dataclass(frozen=True)
class HeartbeatEvent(Event):
    node_id: str = "tango-core-01"
    uptime_seconds: float = 0.0
    queue_depth: int = 0
    active_connections: Dict[str, bool] = field(default_factory=dict)
    reconciled_ok: bool = True
