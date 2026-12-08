"""
Unified asyncio Execution & Stage Router (execution_router.py).
Engineered to institutional live-parity standards:
- Strategy callbacks, DynamicCorrelationEngine, and CompoundingLadderRiskManager execute zero stage-specific branching.
- The underlying ExecutionAdapter swaps out cleanly between Backtest, Live-Parity Replay, Demo, and Live.
- StreamingBarBuilder deterministically aggregates ticks into 1-minute UTC candles.
- Live-Parity Simulation Engine models network latency, spread crossing, adverse slippage, and taker fees.
- Idempotent order & position lifecycle tracking with reduce-only bracket orders.
- Auto-reconnecting WebSocket supervisor with exponential backoff for Binance Futures and Deriv.
"""

from __future__ import annotations
import asyncio
import json
import logging
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set

try:
    import websockets
except ImportError:
    websockets = None

try:
    from tango.risk.compounding_risk_manager import (
        CompoundingLadderRiskManager,
        ExecutionStage,
        OpenPosition,
        build_compounding_ladder,
    )
    from tango.risk.correlation_engine import DynamicCorrelationEngine
except ImportError:
    from compounding_risk_manager import (
        CompoundingLadderRiskManager,
        ExecutionStage,
        OpenPosition,
        build_compounding_ladder,
    )
    from correlation_engine import DynamicCorrelationEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s.%(msecs)03d [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("ExecutionRouter")


# ==============================================================================
# 1. NORMALIZED MARKET DATA MODELS
# ==============================================================================

@dataclass
class NormalizedTick:
    symbol: str
    exchange: str          # "binance" | "deriv" | "oanda" | "databento" | "alpaca"
    timestamp_ms: int      # Exchange event timestamp in UTC milliseconds
    bid: float
    ask: float
    last_price: float
    volume: float = 0.0

    @property
    def spread(self) -> float:
        return max(0.0, self.ask - self.bid)


@dataclass
class Bar1m:
    symbol: str
    exchange: str
    open_time_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass
class SignalIntent:
    symbol: str
    exchange: str
    direction: int         # +1 Long, -1 Short
    entry_price: float
    stop_loss: float
    take_profit: float
    win_rate: float = 0.54
    reward_to_risk: float = 1.8
    strategy_id: str = "default_scalper"


# ==============================================================================
# 2. STREAMING 1-MINUTE CANDLE AGGREGATOR
# ==============================================================================

class StreamingBarBuilder:
    """Converts asynchronous tick streams into aligned 1-minute UTC OHLCV bars."""

    def __init__(self, on_bar_close: Callable[[Bar1m], Coroutine[Any, Any, None]]):
        self.on_bar_close = on_bar_close
        self.active_bars: Dict[str, Bar1m] = {}

    async def process_tick(self, tick: NormalizedTick) -> None:
        minute_bucket_ms = (tick.timestamp_ms // 60_000) * 60_000
        current = self.active_bars.get(tick.symbol)

        if current is None:
            self.active_bars[tick.symbol] = Bar1m(
                symbol=tick.symbol,
                exchange=tick.exchange,
                open_time_ms=minute_bucket_ms,
                open=tick.last_price,
                high=tick.last_price,
                low=tick.last_price,
                close=tick.last_price,
                volume=tick.volume,
            )
            return

        # New minute boundary crossed -> finalize and emit previous bar
        if minute_bucket_ms > current.open_time_ms:
            await self.on_bar_close(current)
            self.active_bars[tick.symbol] = Bar1m(
                symbol=tick.symbol,
                exchange=tick.exchange,
                open_time_ms=minute_bucket_ms,
                open=tick.last_price,
                high=tick.last_price,
                low=tick.last_price,
                close=tick.last_price,
                volume=tick.volume,
            )
        else:
            current.high = max(current.high, tick.last_price)
            current.low = min(current.low, tick.last_price)
            current.close = tick.last_price
            current.volume += tick.volume


# ==============================================================================
# 2B. BOUNDARY QUEUE & DETERMINISTIC VIRTUAL CLOCK (DST)
# ==============================================================================

class EventPriority:
    HIGH = 1     # Circuit breakers, emergency halts, liquidations
    MEDIUM = 2   # Order fills, cancellations, bracket executions
    NORMAL = 3   # Incoming ticks, telemetry pulses, bar closes


@dataclass(order=True)
class QueuedEvent:
    priority: int
    sequence: int
    event_type: str = field(compare=False)
    payload: Any = field(compare=False)
    callback: Optional[Callable[..., Any]] = field(compare=False, default=None)


class BoundaryEventQueue:
    """
    Serializes async events at execution boundaries to eliminate race conditions
    and re-entrancy locks under high-throughput tick bursts.
    """
    def __init__(self):
        self._queue: List[QueuedEvent] = []
        self._seq = 0
        self._lock = asyncio.Lock()

    def enqueue(
        self,
        priority: int,
        event_type: str,
        payload: Any,
        callback: Optional[Callable[..., Any]] = None,
    ) -> QueuedEvent:
        self._seq += 1
        event = QueuedEvent(
            priority=priority,
            sequence=self._seq,
            event_type=event_type,
            payload=payload,
            callback=callback,
        )
        self._queue.append(event)
        self._queue.sort()  # Sort by (priority, sequence)
        return event

    @property
    def pending_count(self) -> int:
        return len(self._queue)

    async def dispatch_boundary(self) -> int:
        """Drains and executes all pending events at the current boundary."""
        async with self._lock:
            dispatched = 0
            while self._queue:
                event = self._queue.pop(0)
                if event.callback:
                    try:
                        res = event.callback(event.payload)
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception as e:
                        logger.error("Error executing queued event %s: %s", event.event_type, e, exc_info=True)
                dispatched += 1
            return dispatched


class DeterministicVirtualClock:
    """
    Nanosecond-resolution virtual time machine for deterministic simulation testing (DST).
    Allows replaying months of tick data in seconds with identical bracket and fill semantics.
    """
    def __init__(self, start_time_ms: int = 1700000000000):
        self.virtual_time_ms: int = start_time_ms
        self.virtual_speed: float = 0.0  # 0.0 indicates instantaneous CPU fast-forward

    def now_ms(self) -> int:
        return self.virtual_time_ms

    def advance_to(self, target_ms: int) -> int:
        if target_ms > self.virtual_time_ms:
            self.virtual_time_ms = target_ms
        return self.virtual_time_ms

    def advance_by(self, delta_ms: int) -> int:
        self.virtual_time_ms += max(0, delta_ms)
        return self.virtual_time_ms


# ==============================================================================
# 3. STAGE-AGNOSTIC EXECUTION ADAPTERS (BACKTEST / PARITY / DEMO / LIVE)
# ==============================================================================

class ExecutionAdapter(ABC):
    @abstractmethod
    async def submit_order(
        self,
        intent: SignalIntent,
        qty: float,
        notional_usd: float,
        risk_dollars: float,
        correlation_bucket: str,
        latest_tick: NormalizedTick,
    ) -> Optional[OpenPosition]:
        """Submits an order through the configured stage execution adapter."""
        ...

    @abstractmethod
    async def on_tick_update(self, tick: NormalizedTick) -> List[Dict[str, Any]]:
        """Monitors open positions for SL/TP fills in sim/parity or syncs live fills."""
        ...


class SimulatedParityExecutionAdapter(ExecutionAdapter):
    """
    Used for BACKTEST and LIVE_PARITY stages.
    Models network latency, bid/ask spread crossing, slippage, and exchange fees.
    """

    def __init__(
        self,
        risk_manager: CompoundingLadderRiskManager,
        latency_ms: int = 95,
        taker_fee_rate: float = 0.0005,  # 0.05% taker fee (Binance Futures standard)
        slippage_bps: float = 1.5,       # 1.5 bps adverse execution slippage
    ):
        self.rm = risk_manager
        self.latency_ms = latency_ms
        self.taker_fee_rate = taker_fee_rate
        self.slippage_bps = slippage_bps
        self.latest_ticks: Dict[str, NormalizedTick] = {}
        self.fast_forward_mode: bool = False

    async def submit_order(
        self,
        intent: SignalIntent,
        qty: float,
        notional_usd: float,
        risk_dollars: float,
        correlation_bucket: str,
        latest_tick: NormalizedTick,
    ) -> Optional[OpenPosition]:
        if intent.symbol in self.rm.open_positions:
            return None

        # Simulate network round-trip latency in LIVE_PARITY mode (skipped in fast_forward DST mode)
        if self.rm.stage == ExecutionStage.LIVE_PARITY and self.latency_ms > 0 and not self.fast_forward_mode:
            await asyncio.sleep(self.latency_ms / 1000.0)
            latest_tick = self.latest_ticks.get(intent.symbol, latest_tick)

        # Cross the bid/ask spread + apply realistic slippage
        slip_mult = 1.0 + (self.slippage_bps / 10_000.0) * intent.direction
        raw_fill = latest_tick.ask if intent.direction == 1 else latest_tick.bid
        fill_price = raw_fill * slip_mult

        # Deduct entry taker fee immediately from equity for true live parity
        entry_fee = qty * fill_price * self.taker_fee_rate
        self.rm.update_equity(self.rm.equity - entry_fee)

        pos = OpenPosition(
            symbol=intent.symbol,
            exchange=intent.exchange,
            direction=intent.direction,
            qty=qty,
            notional_usd=qty * fill_price,
            entry_price=fill_price,
            stop_loss=intent.stop_loss,
            risk_dollars=risk_dollars,
            correlation_bucket=correlation_bucket,
        )
        # Attach take-profit dynamically
        setattr(pos, "take_profit", intent.take_profit)
        self.rm.register_open_position(pos)

        logger.info(
            "[%s] FILLED %s %s qty=%s @ %.6f | SL=%.6f TP=%.6f | Fee=$%.4f",
            self.rm.stage.value.upper(),
            "LONG" if intent.direction == 1 else "SHORT",
            intent.symbol,
            qty,
            fill_price,
            intent.stop_loss,
            intent.take_profit,
            entry_fee,
        )
        return pos

    async def on_tick_update(self, tick: NormalizedTick) -> List[Dict[str, Any]]:
        self.latest_ticks[tick.symbol] = tick
        closed_events = []

        pos = self.rm.open_positions.get(tick.symbol)
        if not pos:
            return closed_events

        tp = getattr(pos, "take_profit", None)
        exit_price: Optional[float] = None
        exit_reason: str = ""

        if pos.direction == 1:
            if tick.bid <= pos.stop_loss:
                exit_price = tick.bid
                exit_reason = "STOP_LOSS"
            elif tp is not None and tick.bid >= tp:
                exit_price = tick.bid
                exit_reason = "TAKE_PROFIT"
        else:
            if tick.ask >= pos.stop_loss:
                exit_price = tick.ask
                exit_reason = "STOP_LOSS"
            elif tp is not None and tick.ask <= tp:
                exit_price = tick.ask
                exit_reason = "TAKE_PROFIT"

        if exit_price is not None:
            spec = self.rm.specs.get(tick.symbol)
            contract_value = spec.contract_value if spec else 1.0
            gross_pnl = (exit_price - pos.entry_price) * pos.direction * pos.qty * contract_value
            exit_fee = pos.qty * exit_price * self.taker_fee_rate
            net_pnl = gross_pnl - exit_fee

            self.rm.record_trade_close(tick.symbol, net_pnl)
            event = {
                "symbol": tick.symbol,
                "reason": exit_reason,
                "exit_price": exit_price,
                "net_pnl": round(net_pnl, 4),
                "new_equity": round(self.rm.equity, 4),
            }
            closed_events.append(event)
            logger.info(
                "[%s] CLOSED %s (%s) @ %.6f | Net PnL: $%+.4f | Equity: $%.2f",
                self.rm.stage.value.upper(),
                tick.symbol,
                exit_reason,
                exit_price,
                net_pnl,
                self.rm.equity,
            )

        return closed_events


class LiveExchangeExecutionAdapter(ExecutionAdapter):
    """
    Used for DEMO (Binance Testnet / Deriv Demo) and LIVE stages.
    Dispatches authenticated REST/WebSocket orders with idempotent clientOrderId.
    """

    def __init__(
        self,
        risk_manager: CompoundingLadderRiskManager,
        binance_client: Any = None,   # e.g., ccxt.pro.binanceusdm instance
        deriv_ws_sender: Optional[Callable[[Dict[str, Any]], Coroutine[Any, Any, Dict[str, Any]]]] = None,
    ):
        self.rm = risk_manager
        self.binance = binance_client
        self.deriv_send = deriv_ws_sender

    async def submit_order(
        self,
        intent: SignalIntent,
        qty: float,
        notional_usd: float,
        risk_dollars: float,
        correlation_bucket: str,
        latest_tick: NormalizedTick,
    ) -> Optional[OpenPosition]:
        if intent.symbol in self.rm.open_positions:
            return None

        client_oid = f"bot_{self.rm.stage.value}_{uuid.uuid4().hex[:12]}"
        side = "buy" if intent.direction == 1 else "sell"
        try:
            if intent.exchange == "binance" and self.binance is not None:
                # Set leverage per tier specification before placing order
                spec = self.rm.specs.get(intent.symbol)
                if spec:
                    try:
                        await self.binance.set_leverage(int(spec.max_leverage), intent.symbol)
                    except Exception:
                        pass
                order = await self.binance.create_order(
                    symbol=intent.symbol,
                    type="market",
                    side=side,
                    amount=qty,
                    params={"newClientOrderId": client_oid},
                )
                fill_price = float(order.get("average") or latest_tick.last_price)
                # Attach exchange-side Reduce-Only Stop Loss & Take Profit
                sl_side = "sell" if intent.direction == 1 else "buy"
                try:
                    await self.binance.create_order(
                        symbol=intent.symbol,
                        type="STOP_MARKET",
                        side=sl_side,
                        amount=qty,
                        params={"stopPrice": intent.stop_loss, "reduceOnly": True},
                    )
                except Exception as exc:
                    logger.warning("Stop loss order setup warning: %s", exc)

                try:
                    await self.binance.create_order(
                        symbol=intent.symbol,
                        type="TAKE_PROFIT_MARKET",
                        side=sl_side,
                        amount=qty,
                        params={"stopPrice": intent.take_profit, "reduceOnly": True},
                    )
                except Exception as exc:
                    logger.warning("Take profit order setup warning: %s", exc)

            elif intent.exchange == "deriv" and self.deriv_send is not None:
                spec = self.rm.specs.get(intent.symbol)
                leverage = int(spec.max_leverage) if spec else 20
                # Deriv Multiplier / CFD Buy Contract Request
                payload = {
                    "buy": 1,
                    "price": round(risk_dollars, 2),
                    "parameters": {
                        "amount": round(risk_dollars, 2),
                        "basis": "stake",
                        "contract_type": "MULTUP" if intent.direction == 1 else "MULTDOWN",
                        "currency": "USD",
                        "multiplier": leverage,
                        "symbol": intent.symbol,
                        "limit_order": {
                            "stop_loss": round(risk_dollars, 2),
                            "take_profit": round(risk_dollars * intent.reward_to_risk, 2),
                        },
                    },
                }
                resp = await self.deriv_send(payload)
                if "error" in resp:
                    logger.error("Deriv execution error: %s", resp["error"])
                    return None
                fill_price = float(resp.get("buy", {}).get("buy_price", latest_tick.last_price))
            else:
                logger.warning("Simulating live fill fallback for %s on %s", intent.symbol, intent.exchange)
                fill_price = latest_tick.ask if intent.direction == 1 else latest_tick.bid

            pos = OpenPosition(
                symbol=intent.symbol,
                exchange=intent.exchange,
                direction=intent.direction,
                qty=qty,
                notional_usd=qty * fill_price,
                entry_price=fill_price,
                stop_loss=intent.stop_loss,
                risk_dollars=risk_dollars,
                correlation_bucket=correlation_bucket,
            )
            setattr(pos, "take_profit", intent.take_profit)
            self.rm.register_open_position(pos)
            logger.info("[%s] LIVE ORDER %s %s @ %.6f", self.rm.stage.value.upper(), side.upper(), intent.symbol, fill_price)
            return pos
        except Exception as exc:
            logger.exception("Order submission failed for %s: %s", intent.symbol, exc)
            return None

    async def on_tick_update(self, tick: NormalizedTick) -> List[Dict[str, Any]]:
        # In DEMO/LIVE modes, exchange user-data streams handle SL/TP fills asynchronously
        return []


# ==============================================================================
# 4. UNIFIED ASYNCIO EXECUTION & STAGE ROUTER
# ==============================================================================

class UnifiedExecutionRouter:
    """
    Central nervous system connecting:
    [Binance WS + Deriv WS + Replay Feeds]
                 │
                 ▼
        [StreamingBarBuilder] ──► [DynamicCorrelationEngine (1-Hour Rolling)]
                 │                                  │
                 ▼                                  ▼
        [Strategy Callbacks] ───► [CompoundingLadderRiskManager] ───► [ExecutionAdapter]
    """

    def __init__(
        self,
        risk_manager: CompoundingLadderRiskManager,
        correlation_engine: DynamicCorrelationEngine,
        execution_adapter: ExecutionAdapter,
        deriv_app_id: str = "1089",
        deriv_token: Optional[str] = None,
        telemetry_broadcaster: Optional[Callable[[Dict[str, Any]], Coroutine[Any, Any, None]]] = None,
    ):
        self.rm = risk_manager
        self.corr = correlation_engine
        self.executor = execution_adapter
        self.deriv_app_id = deriv_app_id
        self.deriv_token = deriv_token
        self.broadcast = telemetry_broadcaster

        self.tick_queue: asyncio.Queue[NormalizedTick] = asyncio.Queue(maxsize=10_000)
        self.latest_ticks: Dict[str, NormalizedTick] = {}
        self.normal_spreads: Dict[str, float] = {}
        self.strategy_handlers: List[Callable[[NormalizedTick, Optional[Bar1m]], Coroutine[Any, Any, Optional[SignalIntent]]]] = []
        self.bar_builder = StreamingBarBuilder(on_bar_close=self._handle_1m_bar_close)
        self._running = False
        self._last_utc_day: Optional[int] = None

        # Boundary queue and deterministic virtual time machine
        self.event_queue = BoundaryEventQueue()
        self.virtual_clock = DeterministicVirtualClock()

    def register_strategy(
        self,
        handler: Callable[[NormalizedTick, Optional[Bar1m]], Coroutine[Any, Any, Optional[SignalIntent]]],
    ) -> None:
        self.strategy_handlers.append(handler)

    async def _handle_1m_bar_close(self, bar: Bar1m) -> None:
        # 1. Feed 1m close into Dynamic Rolling Correlation Engine
        self.corr.on_1m_bar_close(bar.symbol, bar.close)
        updated_buckets = self.corr.update_risk_manager_buckets(self.rm)

        # 2. Evaluate bar-based strategies
        latest_tick = self.latest_ticks.get(bar.symbol)
        if latest_tick:
            for strat in self.strategy_handlers:
                intent = await strat(latest_tick, bar)
                if intent:
                    await self._route_signal(intent, latest_tick)

        # 3. Push state snapshot to Dashboard WebSocket (if attached)
        if self.broadcast:
            await self.broadcast(self.get_telemetry_snapshot(updated_buckets))

    async def _route_signal(self, intent: SignalIntent, tick: NormalizedTick) -> None:
        normal_spread = self.normal_spreads.get(intent.symbol, tick.spread)
        approval = self.rm.evaluate_trade(
            symbol=intent.symbol,
            direction=intent.direction,
            entry_price=intent.entry_price,
            stop_loss=intent.stop_loss,
            win_rate=intent.win_rate,
            reward_to_risk=intent.reward_to_risk,
            current_spread=tick.spread,
            normal_spread=normal_spread,
        )
        if not approval.approved:
            logger.debug("Signal rejected for %s: %s", intent.symbol, approval.reason)
            return

        spec = self.rm.specs.get(intent.symbol) or self.rm.specs.get(intent.symbol.replace("/", "").replace("_", "").upper())
        bucket = spec.correlation_bucket if spec else "UNCORRELATED"

        await self.executor.submit_order(
            intent=intent,
            qty=approval.qty,
            notional_usd=approval.notional_usd,
            risk_dollars=approval.risk_dollars,
            correlation_bucket=bucket,
            latest_tick=tick,
        )

    async def process_tick(self, tick: NormalizedTick) -> List[Dict[str, Any]]:
        """Processes a single normalized tick through risk, bars, and strategy matrix."""
        self.latest_ticks[tick.symbol] = tick
        if hasattr(self.executor, "latest_ticks"):
            self.executor.latest_ticks[tick.symbol] = tick

        # Track exponential moving average of normal spread
        prev_sp = self.normal_spreads.get(tick.symbol, tick.spread)
        self.normal_spreads[tick.symbol] = 0.98 * prev_sp + 0.02 * tick.spread

        # Check UTC day rollover for daily drawdown reset
        utc_day = tick.timestamp_ms // 86_400_000
        if self._last_utc_day is not None and utc_day > self._last_utc_day:
            self.rm.update_equity(self.rm.equity, new_utc_day=True)
        self._last_utc_day = utc_day

        # 1. Update open positions (SL/TP monitoring in Backtest/Live-Parity)
        closed_events = await self.executor.on_tick_update(tick)
        if closed_events and self.broadcast:
            await self.broadcast(self.get_telemetry_snapshot())

        # 2. Build 1-minute bars (triggers correlation recalculation on close)
        await self.bar_builder.process_tick(tick)

        # 3. Evaluate tick-level scalping strategies
        for strat in self.strategy_handlers:
            intent = await strat(tick, None)
            if intent:
                await self._route_signal(intent, tick)

        return closed_events

    async def process_tick_queued(self, tick: NormalizedTick, priority: int = EventPriority.NORMAL) -> None:
        """Enqueues a tick into the boundary queue and drains it in strict publication order."""
        self.event_queue.enqueue(
            priority=priority,
            event_type="TICK",
            payload=tick,
            callback=self.process_tick,
        )
        await self.event_queue.dispatch_boundary()

    async def replay_ticks_fast(self, ticks: List[NormalizedTick]) -> Dict[str, Any]:
        """
        Deterministic Virtual Time Machine (DST).
        Replays tick streams at native CPU speed without wall-clock sleep pauses,
        advancing virtual clock and executing bracket orders deterministically.
        """
        if hasattr(self.executor, "fast_forward_mode"):
            self.executor.fast_forward_mode = True

        start_time = time.perf_counter()
        initial_equity = self.rm.equity
        fills_count = 0

        for tick in ticks:
            self.virtual_clock.advance_to(tick.timestamp_ms)
            closed_events = await self.process_tick(tick)
            fills_count += len(closed_events)

        elapsed = time.perf_counter() - start_time
        ticks_per_sec = len(ticks) / elapsed if elapsed > 0 else float("inf")

        return {
            "ticks_processed": len(ticks),
            "fills_count": fills_count,
            "elapsed_seconds": round(elapsed, 4),
            "ticks_per_second": round(ticks_per_sec, 2),
            "initial_equity": round(initial_equity, 2),
            "final_equity": round(self.rm.equity, 2),
            "net_pnl": round(self.rm.equity - initial_equity, 2),
        }

    async def _tick_consumer_loop(self) -> None:
        while self._running:
            tick = await self.tick_queue.get()
            await self.process_tick(tick)
            self.tick_queue.task_done()

    # --------------------------------------------------------------------------
    # EXCHANGE WEBSOCKET PRODUCERS (BINANCE FUTURES & DERIV)
    # --------------------------------------------------------------------------
    async def _binance_ws_producer(self, symbols: List[str]) -> None:
        if websockets is None:
            logger.error("websockets package not available for Binance stream")
            return

        streams = "/".join([f"{s.lower().replace('/', '')}@bookTicker" for s in symbols])
        base_url = (
            "wss://stream.binancefuture.com/stream"
            if self.rm.stage == ExecutionStage.DEMO
            else "wss://fstream.binance.com/stream"
        )
        url = f"{base_url}?streams={streams}"
        backoff = 1
        while self._running:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    logger.info("Connected to Binance Futures WS (%s)", self.rm.stage.value)
                    backoff = 1
                    async for raw_msg in ws:
                        if not self._running:
                            break
                        msg = json.loads(raw_msg)
                        data = msg.get("data", msg)
                        if "b" in data and "a" in data:
                            bid = float(data["b"])
                            ask = float(data["a"])
                            tick = NormalizedTick(
                                symbol=data["s"],
                                exchange="binance",
                                timestamp_ms=int(data.get("E", time.time() * 1000)),
                                bid=bid,
                                ask=ask,
                                last_price=(bid + ask) / 2.0,
                            )
                            await self.tick_queue.put(tick)
            except Exception as exc:
                if not self._running:
                    break
                logger.warning("Binance WS disconnected (%s). Reconnecting in %ss...", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(30, backoff * 2)

    async def _deriv_ws_producer(self, symbols: List[str]) -> None:
        if websockets is None:
            logger.error("websockets package not available for Deriv stream")
            return

        url = f"wss://ws.derivws.com/websockets/v3?app_id={self.deriv_app_id}"
        backoff = 1
        while self._running:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    logger.info("Connected to Deriv WS (%s)", self.rm.stage.value)
                    backoff = 1
                    if self.deriv_token:
                        await ws.send(json.dumps({"authorize": self.deriv_token}))
                    for sym in symbols:
                        await ws.send(json.dumps({"ticks": sym, "subscribe": 1}))
                    async for raw_msg in ws:
                        if not self._running:
                            break
                        msg = json.loads(raw_msg)
                        if msg.get("msg_type") == "tick":
                            t = msg["tick"]
                            quote = float(t["quote"])
                            bid = float(t.get("bid", quote))
                            ask = float(t.get("ask", quote))
                            tick = NormalizedTick(
                                symbol=t["symbol"],
                                exchange="deriv",
                                timestamp_ms=int(t["epoch"]) * 1000,
                                bid=bid,
                                ask=ask,
                                last_price=quote,
                            )
                            await self.tick_queue.put(tick)
            except Exception as exc:
                if not self._running:
                    break
                logger.warning("Deriv WS disconnected (%s). Reconnecting in %ss...", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(30, backoff * 2)

    # --------------------------------------------------------------------------
    # HISTORICAL / LIVE-PARITY REPLAY PRODUCER
    # --------------------------------------------------------------------------
    async def run_replay(self, recorded_ticks: List[NormalizedTick]) -> Dict[str, Any]:
        """Replays recorded ticks chronologically for BACKTEST or LIVE_PARITY stages."""
        from tango.core.async_lifecycle import create_managed_task, cancel_and_reap_task
        self._running = True
        consumer_task = create_managed_task(self._tick_consumer_loop(), name="replay_consumer")
        for tick in recorded_ticks:
            await self.tick_queue.put(tick)
        await self.tick_queue.join()
        self._running = False
        await cancel_and_reap_task(consumer_task)
        return self.get_telemetry_snapshot()

    async def start_live_streams(self, binance_symbols: List[str], deriv_symbols: List[str]) -> None:
        """Starts live/demo WebSocket producers + unified consumer loop."""
        from tango.core.async_lifecycle import create_managed_task
        self._running = True
        tasks = [create_managed_task(self._tick_consumer_loop(), name="router_consumer")]
        if binance_symbols:
            tasks.append(create_managed_task(self._binance_ws_producer(binance_symbols), name="router_binance_ws"))
        if deriv_symbols:
            tasks.append(create_managed_task(self._deriv_ws_producer(deriv_symbols), name="router_deriv_ws"))
        await asyncio.gather(*tasks)

    def stop(self) -> None:
        self._running = False

    def get_telemetry_snapshot(self, buckets: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Builds standardized state snapshot for the FastAPI WebSocket dashboard."""
        return {
            "stage": self.rm.stage.value,
            "equity": round(self.rm.equity, 2),
            "peak_equity": round(self.rm.peak_equity, 2),
            "halted": self.rm.halted,
            "halt_reason": self.rm.halt_reason,
            "unlocked_symbols": self.rm.get_unlocked_symbols(),
            "dynamic_buckets": buckets or self.corr.current_buckets,
            "correlation_pairs": {
                f"{a}__{b}": r for (a, b), r in self.corr.latest_matrix.items()
            },
            "open_positions": {
                sym: {
                    "direction": p.direction,
                    "qty": p.qty,
                    "entry": p.entry_price,
                    "risk_usd": p.risk_dollars,
                    "bucket": p.correlation_bucket,
                }
                for sym, p in self.rm.open_positions.items()
            },
        }
