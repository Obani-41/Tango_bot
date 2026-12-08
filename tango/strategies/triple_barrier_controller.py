"""
Triple-Barrier Position Controller (Adapted from Hummingbot Strategy V2)
=======================================================================
Implements Marcos López de Prado's Triple Barrier Method + Trailing Stop
for automated, deterministic scalp position lifecycles in Tango.

Four Barrier Logic:
1. Upper Barrier (Take Profit): Predefined positive return target in basis points.
2. Lower Barrier (Stop Loss): Predefined maximum drawdown limit in basis points.
3. Vertical Barrier (Time Limit): Maximum holding duration (in seconds) to prevent capital stagnation.
4. Trailing Stop Barrier: Dynamic trailing profit capture once activation hurdle is breached.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional
import time


@dataclass
class TripleBarrierConfig:
    take_profit_bps: Decimal = Decimal("25.0")               # +0.25% TP
    stop_loss_bps: Decimal = Decimal("15.0")                 # -0.15% SL
    time_limit_sec: float = 60.0                             # 60s max holding time
    trailing_stop_activation_bps: Optional[Decimal] = None   # e.g., +12.0 bps
    trailing_stop_delta_bps: Optional[Decimal] = None        # e.g., 5.0 bps retracement


@dataclass
class BarrierExitSignal:
    position_id: str
    symbol: str
    side: str  # "LONG" or "SHORT"
    exit_reason: str  # "TAKE_PROFIT", "STOP_LOSS", "TIME_LIMIT", "TRAILING_STOP"
    entry_price: Decimal
    exit_price: Decimal
    quantity: Decimal
    pnl_bps: Decimal
    holding_time_sec: float
    order_type: str = "MARKET"


@dataclass
class TrackedPosition:
    position_id: str
    symbol: str
    side: str  # "LONG" or "SHORT"
    entry_price: Decimal
    quantity: Decimal
    entry_timestamp: float
    peak_favorable_price: Decimal
    trailing_active: bool = False
    is_closed: bool = False


class TripleBarrierController:
    def __init__(self, config: Optional[TripleBarrierConfig] = None):
        self.config = config or TripleBarrierConfig()
        self._positions: Dict[str, TrackedPosition] = {}
        self._closed_positions: Dict[str, BarrierExitSignal] = {}

    def open_position(
        self,
        position_id: str,
        symbol: str,
        side: str,
        entry_price: Decimal,
        quantity: Decimal,
        timestamp: Optional[float] = None,
    ) -> TrackedPosition:
        """Registers a newly filled position for triple barrier monitoring."""
        ts = timestamp if timestamp is not None else time.time()
        s = side.upper()
        if s not in ("LONG", "SHORT", "BUY", "SELL"):
            raise ValueError(f"Invalid side: {side}")
        normalized_side = "LONG" if s in ("LONG", "BUY") else "SHORT"

        pos = TrackedPosition(
            position_id=position_id,
            symbol=symbol,
            side=normalized_side,
            entry_price=entry_price,
            quantity=quantity,
            entry_timestamp=ts,
            peak_favorable_price=entry_price,
            trailing_active=False,
            is_closed=False,
        )
        self._positions[position_id] = pos
        return pos

    def evaluate_tick(
        self,
        position_id: str,
        current_price: Decimal,
        current_timestamp: Optional[float] = None,
    ) -> Optional[BarrierExitSignal]:
        """
        Evaluates active position against the 3+1 barriers.
        Returns BarrierExitSignal if any barrier is hit, marking position closed.
        """
        pos = self._positions.get(position_id)
        if not pos or pos.is_closed:
            return None

        ts = current_timestamp if current_timestamp is not None else time.time()
        holding_time = max(0.0, ts - pos.entry_timestamp)

        # 1. Calculate PnL in Basis Points
        if pos.side == "LONG":
            pnl_bps = ((current_price - pos.entry_price) / pos.entry_price) * Decimal("10000.0")
            # Update peak favorable price
            if current_price > pos.peak_favorable_price:
                pos.peak_favorable_price = current_price
        else:  # SHORT
            pnl_bps = ((pos.entry_price - current_price) / pos.entry_price) * Decimal("10000.0")
            # Update peak favorable price (lowest price seen is best for short)
            if current_price < pos.peak_favorable_price:
                pos.peak_favorable_price = current_price

        # Barrier 1: Lower Barrier (Stop Loss)
        if pnl_bps <= -self.config.stop_loss_bps:
            return self._emit_exit(pos, "STOP_LOSS", current_price, pnl_bps, holding_time)

        # Barrier 2: Trailing Stop
        if (
            self.config.trailing_stop_activation_bps is not None
            and self.config.trailing_stop_delta_bps is not None
        ):
            # Check activation
            if pnl_bps >= self.config.trailing_stop_activation_bps:
                pos.trailing_active = True

            if pos.trailing_active:
                if pos.side == "LONG":
                    peak_gain_bps = ((pos.peak_favorable_price - pos.entry_price) / pos.entry_price) * Decimal("10000.0")
                else:
                    peak_gain_bps = ((pos.entry_price - pos.peak_favorable_price) / pos.entry_price) * Decimal("10000.0")
                
                retracement_bps = peak_gain_bps - pnl_bps
                if retracement_bps >= self.config.trailing_stop_delta_bps:
                    return self._emit_exit(pos, "TRAILING_STOP", current_price, pnl_bps, holding_time)

        # Barrier 3: Upper Barrier (Take Profit)
        if pnl_bps >= self.config.take_profit_bps:
            return self._emit_exit(pos, "TAKE_PROFIT", current_price, pnl_bps, holding_time)

        # Barrier 4: Vertical Barrier (Time Limit)
        if holding_time >= self.config.time_limit_sec:
            return self._emit_exit(pos, "TIME_LIMIT", current_price, pnl_bps, holding_time)

        return None

    def _emit_exit(
        self,
        pos: TrackedPosition,
        reason: str,
        exit_price: Decimal,
        pnl_bps: Decimal,
        holding_time: float,
    ) -> BarrierExitSignal:
        pos.is_closed = True
        self._positions.pop(pos.position_id, None)

        signal = BarrierExitSignal(
            position_id=pos.position_id,
            symbol=pos.symbol,
            side=pos.side,
            exit_reason=reason,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            quantity=pos.quantity,
            pnl_bps=Decimal(str(round(pnl_bps, 2))),
            holding_time_sec=holding_time,
            order_type="MARKET",
        )
        self._closed_positions[pos.position_id] = signal
        return signal

    @property
    def active_positions(self) -> List[TrackedPosition]:
        return list(self._positions.values())

    @property
    def closed_positions(self) -> List[BarrierExitSignal]:
        return list(self._closed_positions.values())
