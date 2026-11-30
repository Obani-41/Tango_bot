"""
Event-Driven Backtesting Engine with Next-Bar-Fill Anti-Lookahead Guarantee.
Simulates clock, orders, fills, realistic slippage, maker/taker fees, intrabar SL/TP brackets,
and Reading B risk rules.
"""

from __future__ import annotations
import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Any

from tango.core.enums import OrderSide, OrderType, OrderStatus, ExecutionMode
from tango.core.models import Bar, Signal, Order, Fill, Position, Portfolio, utc_now
from tango.strategies.base import Strategy


class SimulatedClock:
    def __init__(self, start_time: datetime):
        self.current_time = start_time

    def set_time(self, new_time: datetime) -> None:
        self.current_time = new_time


class BacktestEngine:
    def __init__(
        self,
        initial_cash: Decimal = Decimal("10000.00"),
        taker_fee_bps: float = 4.0,   # 0.04% taker fee
        maker_fee_bps: float = 2.0,   # 0.02% maker fee
        slippage_bps: float = 1.5,    # 1.5 bps slippage
    ):
        self.initial_cash = initial_cash
        self.taker_fee_rate = Decimal(str(taker_fee_bps)) / Decimal("10000")
        self.maker_fee_rate = Decimal(str(maker_fee_bps)) / Decimal("10000")
        self.slippage_rate = Decimal(str(slippage_bps)) / Decimal("10000")

    def run(self, strategy: Strategy, bars: List[Bar]) -> Dict[str, Any]:
        if not bars:
            return {"error": "No bars provided"}

        cash = self.initial_cash
        position_qty = Decimal("0")
        position_entry_price = Decimal("0")
        position_side = OrderSide.FLAT
        active_stop_loss: Optional[Decimal] = None
        active_take_profit: Optional[Decimal] = None

        strategy.on_start()
        clock = SimulatedClock(bars[0].timestamp)

        equity_curve: List[Dict[str, Any]] = []
        trades: List[Dict[str, Any]] = []
        pending_signal: Optional[Signal] = None

        # Reading B Capital-Allocation simulation state
        cap_multiplier = Decimal("1.0")
        in_probation = False
        triggering_loss = Decimal("0")
        recovered_profit = Decimal("0")
        recovery_target = Decimal("0")

        for i, bar in enumerate(bars):
            clock.set_time(bar.timestamp)

            # Step 1: Execute pending signal from previous bar against THIS bar's open (Anti-lookahead rule)
            if pending_signal:
                fill_price = bar.open

                # Apply slippage
                if pending_signal.side == OrderSide.LONG:
                    fill_price = fill_price * (Decimal("1.0") + self.slippage_rate)
                elif pending_signal.side == OrderSide.SHORT:
                    fill_price = fill_price * (Decimal("1.0") - self.slippage_rate)

                # Determine if closing or reversing an existing position
                if position_qty > Decimal("0") and (position_side != pending_signal.side or pending_signal.side == OrderSide.FLAT):
                    close_qty = min(position_qty, pending_signal.desired_quantity) if pending_signal.side != OrderSide.FLAT else position_qty
                    fee = fill_price * close_qty * self.taker_fee_rate
                    cash -= fee

                    if position_side == OrderSide.LONG:
                        pnl = (fill_price - position_entry_price) * close_qty
                    else:
                        pnl = (position_entry_price - fill_price) * close_qty

                    cash += pnl
                    trades.append({
                        "exit_time": bar.timestamp.isoformat(),
                        "side": position_side.value,
                        "pnl": float(pnl),
                        "fee": float(fee),
                        "return_pct": float((pnl / (position_entry_price * close_qty)) * Decimal("100")),
                        "exit_reason": "SIGNAL_CLOSE" if pending_signal.side == OrderSide.FLAT else "SIGNAL_REVERSE",
                    })

                    # Reading B State Machine Update
                    if pnl < 0:
                        loss = abs(pnl)
                        if not in_probation and loss >= (cash * Decimal("0.02")):
                            in_probation = True
                            cap_multiplier = Decimal("0.25")
                            triggering_loss = loss
                            recovery_target = loss * Decimal("3.0")
                            recovered_profit = Decimal("0")
                    elif in_probation:
                        recovered_profit += pnl
                        if recovered_profit >= recovery_target:
                            in_probation = False
                            cap_multiplier = Decimal("1.0")

                    position_qty -= close_qty
                    if position_qty == Decimal("0"):
                        position_side = OrderSide.FLAT
                        active_stop_loss = None
                        active_take_profit = None

                # Open or add to position if signal is directional (LONG or SHORT)
                if position_qty == Decimal("0") and pending_signal.side in (OrderSide.LONG, OrderSide.SHORT):
                    position_qty = pending_signal.desired_quantity * cap_multiplier
                    position_entry_price = fill_price
                    position_side = pending_signal.side
                    active_stop_loss = pending_signal.stop_loss
                    active_take_profit = pending_signal.take_profit
                    fee = fill_price * position_qty * self.taker_fee_rate
                    cash -= fee

                pending_signal = None

            # Step 1.5: Intrabar Stop-Loss and Take-Profit execution
            if position_qty > Decimal("0"):
                exit_fill: Optional[Decimal] = None
                exit_reason: Optional[str] = None

                if position_side == OrderSide.LONG:
                    if active_stop_loss is not None and bar.low <= active_stop_loss:
                        # Stop Loss triggered (worst-case: gaps or penetrates)
                        exit_fill = min(bar.open, active_stop_loss) * (Decimal("1.0") - self.slippage_rate)
                        exit_reason = "STOP_LOSS"
                    elif active_take_profit is not None and bar.high >= active_take_profit:
                        exit_fill = active_take_profit
                        exit_reason = "TAKE_PROFIT"
                elif position_side == OrderSide.SHORT:
                    if active_stop_loss is not None and bar.high >= active_stop_loss:
                        exit_fill = max(bar.open, active_stop_loss) * (Decimal("1.0") + self.slippage_rate)
                        exit_reason = "STOP_LOSS"
                    elif active_take_profit is not None and bar.low <= active_take_profit:
                        exit_fill = active_take_profit
                        exit_reason = "TAKE_PROFIT"

                if exit_fill is not None:
                    fee = exit_fill * position_qty * self.taker_fee_rate
                    cash -= fee
                    if position_side == OrderSide.LONG:
                        pnl = (exit_fill - position_entry_price) * position_qty
                    else:
                        pnl = (position_entry_price - exit_fill) * position_qty

                    cash += pnl
                    trades.append({
                        "exit_time": bar.timestamp.isoformat(),
                        "side": position_side.value,
                        "pnl": float(pnl),
                        "fee": float(fee),
                        "return_pct": float((pnl / (position_entry_price * position_qty)) * Decimal("100")),
                        "exit_reason": exit_reason,
                    })

                    # Reading B State Machine Update
                    if pnl < 0:
                        loss = abs(pnl)
                        if not in_probation and loss >= (cash * Decimal("0.02")):
                            in_probation = True
                            cap_multiplier = Decimal("0.25")
                            triggering_loss = loss
                            recovery_target = loss * Decimal("3.0")
                            recovered_profit = Decimal("0")
                    elif in_probation:
                        recovered_profit += pnl
                        if recovered_profit >= recovery_target:
                            in_probation = False
                            cap_multiplier = Decimal("1.0")

                    position_qty = Decimal("0")
                    position_side = OrderSide.FLAT
                    active_stop_loss = None
                    active_take_profit = None

            # Step 2: Feed current bar into strategy to generate signal for NEXT bar
            sig = strategy.on_bar(bar)
            if sig:
                pending_signal = sig

            # Step 3: Compute current mark-to-market equity
            unrealized = Decimal("0")
            if position_qty > Decimal("0"):
                if position_side == OrderSide.LONG:
                    unrealized = (bar.close - position_entry_price) * position_qty
                else:
                    unrealized = (position_entry_price - bar.close) * position_qty

            total_equity = cash + unrealized
            equity_curve.append({
                "time": bar.timestamp.isoformat(),
                "equity": float(round(total_equity, 2)),
                "price": float(bar.close),
                "in_probation": in_probation,
            })

        strategy.on_stop()

        # Compute summary metrics
        metrics = self._calculate_metrics(self.initial_cash, equity_curve, trades)
        return {
            "run_id": str(uuid.uuid4()),
            "strategy_id": strategy.strategy_id,
            "symbol": bars[0].symbol if bars else "UNKNOWN",
            "timeframe": strategy.timeframe,
            "start_date": bars[0].timestamp.isoformat() if bars else "",
            "end_date": bars[-1].timestamp.isoformat() if bars else "",
            "initial_cash": float(self.initial_cash),
            "final_equity": equity_curve[-1]["equity"] if equity_curve else float(self.initial_cash),
            "total_trades": len(trades),
            "equity_curve": equity_curve,
            "trades": trades,
            **metrics,
        }

    def _calculate_metrics(
        self,
        initial_cash: Decimal,
        equity_curve: List[Dict[str, Any]],
        trades: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not equity_curve:
            return {}

        equities = [p["equity"] for p in equity_curve]
        final_eq = equities[-1]
        net_profit = final_eq - float(initial_cash)
        return_pct = (net_profit / float(initial_cash)) * 100.0

        # High water mark and Drawdown
        peak = equities[0]
        max_dd_dollars = 0.0
        max_dd_pct = 0.0
        for eq in equities:
            if eq > peak:
                peak = eq
            dd = peak - eq
            dd_pct = (dd / peak) * 100.0 if peak > 0 else 0.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct
                max_dd_dollars = dd

        # Returns series for Sharpe / Sortino
        returns = []
        for i in range(1, len(equities)):
            r = (equities[i] - equities[i - 1]) / equities[i - 1] if equities[i - 1] > 0 else 0.0
            returns.append(r)

        mean_ret = sum(returns) / len(returns) if returns else 0.0
        var_ret = sum(((r - mean_ret) ** 2 for r in returns)) / len(returns) if returns else 0.0
        stdev = math.sqrt(var_ret) if var_ret > 0 else 0.0001

        # Annualized Sharpe (assuming 1-minute bars: 252 * 1440 bars / year)
        annual_factor = math.sqrt(252 * 1440)
        sharpe = (mean_ret / stdev) * annual_factor if stdev > 0 else 0.0

        # Downside stdev for Sortino
        downside_returns = [min(0.0, r) for r in returns]
        downside_var = sum((r ** 2 for r in downside_returns)) / len(returns) if returns else 0.0
        downside_stdev = math.sqrt(downside_var) if downside_var > 0 else 0.0001
        sortino = (mean_ret / downside_stdev) * annual_factor if downside_stdev > 0 else 0.0

        # Trade metrics
        pnls = [t["pnl"] for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [abs(p) for p in pnls if p < 0]
        win_rate = (len(wins) / len(pnls) * 100.0) if pnls else 0.0
        gross_profit = sum(wins)
        gross_loss = sum(losses)
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.0 if gross_profit > 0 else 1.0)

        # Calmar Ratio
        calmar = (return_pct / max_dd_pct) if max_dd_pct > 0 else 0.0

        return {
            "net_profit": round(net_profit, 2),
            "return_pct": round(return_pct, 2),
            "max_drawdown_pct": round(max_dd_pct, 2),
            "max_drawdown_dollars": round(max_dd_dollars, 2),
            "sharpe_ratio": round(sharpe, 2),
            "sortino_ratio": round(sortino, 2),
            "calmar_ratio": round(calmar, 2),
            "win_rate": round(win_rate, 1),
            "profit_factor": round(profit_factor, 2),
            "win_trades": len(wins),
            "loss_trades": len(losses),
            "average_win": round(sum(wins) / len(wins), 2) if wins else 0.0,
            "average_loss": round(sum(losses) / len(losses), 2) if losses else 0.0,
        }
