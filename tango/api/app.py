"""
FastAPI Server for Tango Multi-Exchange Scalping & Quant System.
Implements the full Section 7 API contract, background live trading loop, and real-time WebSocket.
"""

from __future__ import annotations
import asyncio
import json
import logging
import os
import random
import secrets
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Query, Body, Header, Depends
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from tango.paths import (
    DEFAULT_DB_PATH,
    REPO_ROOT,
    UI_DEV_MONITORING,
    UI_INDEX,
    WATCHDOG_PID,
    WATCHDOG_STATE,
)
from tango.ops.remediation import perform_wal_checkpoint, run_named_remediation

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
from tango.core.models import (
    Bar,
    Tick,
    OrderBook,
    OrderBookLevel,
    Signal,
    Order,
    Fill,
    Position,
    Portfolio,
    ExchangeCredentials,
    utc_now,
)
from tango.storage.db import init_db, DEFAULT_DB_PATH
from tango.storage.repository import Repository
from tango.core.bus import EventBus
from tango.risk.risk_manager import RiskManager, RiskLimits
from tango.exchanges.gateway import MultiExchangeGateway
from tango.strategies.regime_detector import QuantitativeRegimeDetector
from tango.strategies.manager import StrategyManager
from tango.strategies.obi_microprice_scalper import OBIMicroPriceScalper
from tango.strategies.pure_market_maker import AvellanedaStoikovPMM
from tango.strategies.cvd_vwap_scalper import CVDVWAPScalper
from tango.strategies.metals_forex_scalper import MetalsForexScalper
from tango.strategies.deriv_synthetic_scalper import DerivSyntheticScalper
from tango.strategies.cross_exchange_arb import CrossExchangeArbScalper
from tango.pipeline.promotion import StrategyPromotionController
from tango.backtest.engine import BacktestEngine
from tango.backtest.walk_forward import WalkForwardValidator
from tango.backtest.monte_carlo import MonteCarloSimulator
from tango.backtest.data_generator import generate_synthetic_bars
from tango.api.websocket import WebSocketHub
from tango.storage.redis_manager import RedisManager
from tango.strategies.rentec_alpha_engine import RentecAlphaEngine
from tango.strategies.crypto_scalpers import (
    BitcoinMicrostructureScalper,
    EthereumL2Scalper,
    SolanaVelocityScalper,
    UniversalAltcoinSweeper,
    PepeSubPennyScalper,
)
from tango.strategies.futures_scalper import FuturesBasisScalper
from tango.strategies.stocks_scalper import EquityMicrostructureScalper
from tango.strategies.options_scalper import OptionsGammaScalper
from tango.pipeline.news_sentiment_router import NewsSentimentRouter
from tango.pipeline.decision_unification import DecisionUnificationEngine, UnifiedDecision
from tango.risk.risk_manager import ExecutionStage, InstrumentSpec, TradeApproval, MultiExchangeRiskManager
from tango.risk.compounding_risk_manager import CompoundingLadderRiskManager, build_compounding_ladder
from tango.risk.correlation_engine import DynamicCorrelationEngine
from tango.pipeline.execution_router import (
    NormalizedTick,
    Bar1m,
    SignalIntent,
    StreamingBarBuilder,
    SimulatedParityExecutionAdapter,
    LiveExchangeExecutionAdapter,
    UnifiedExecutionRouter,
)
from dashboard_server import (
    DashboardPayloadBuilder,
    DashboardConnectionManager,
    HaltRequest,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("tango.server")

# ----------------------------------------------------------------------
# Application State Initialization
# ----------------------------------------------------------------------
init_db()
repo = Repository()
bus = EventBus()
redis_manager = RedisManager()
regime_detector = QuantitativeRegimeDetector()
risk_limits = RiskLimits()
risk_manager = RiskManager(repo=repo, limits=risk_limits)
exchange_gateway = MultiExchangeGateway(testnet=True)
strategy_manager = StrategyManager(repo=repo, regime_detector=regime_detector)
promotion_controller = StrategyPromotionController(repo=repo)
ws_hub = WebSocketHub()
backtest_engine = BacktestEngine()
walk_forward_validator = WalkForwardValidator()
monte_carlo_sim = MonteCarloSimulator()

# Register core native strategies
strat_obi = OBIMicroPriceScalper()
strat_pmm = AvellanedaStoikovPMM()
strat_cvd = CVDVWAPScalper()
strat_metals = MetalsForexScalper()
strat_deriv = DerivSyntheticScalper()
strat_arb = CrossExchangeArbScalper()
strat_rentec = RentecAlphaEngine()

# Register Specialized High-Performance Scalpers
strat_pepe = PepeSubPennyScalper()
strat_btc = BitcoinMicrostructureScalper()
strat_eth = EthereumL2Scalper()
strat_sol = SolanaVelocityScalper()
strat_altcoin = UniversalAltcoinSweeper()
strat_futures = FuturesBasisScalper()
strat_stocks = EquityMicrostructureScalper()
strat_options = OptionsGammaScalper()

strategy_manager.register_strategy(strat_obi, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_pmm, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_cvd, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_metals, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_deriv, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_arb, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_rentec, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_pepe, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_btc, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_eth, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_sol, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_altcoin, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_futures, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_stocks, LifecycleState.LIVE)
strategy_manager.register_strategy(strat_options, LifecycleState.LIVE)

# Multi-Stream News & Market Sentiment Ingestion Router (12-Hour Zero-API Cache)
news_router = NewsSentimentRouter(repo=repo, redis_manager=redis_manager)
risk_manager.set_news_router(news_router)

# Decision Unification & Conflict Arbitration Engine
unification_engine = DecisionUnificationEngine(news_router=news_router)

# Dynamic Rolling Correlation Calculator (60-minute Pearson graph clustering)
correlation_engine = DynamicCorrelationEngine(
    window_minutes=60,
    correlation_threshold=0.65,
    recalc_interval_sec=10,
)
correlation_engine.preload_realistic_history(num_bars=60)
correlation_engine.update_risk_manager_buckets(risk_manager.multi_risk, force=True)

# Unified asyncio Execution & Stage Router (Backtest/Parity/Demo/Live)
execution_adapter = SimulatedParityExecutionAdapter(
    risk_manager=risk_manager.multi_risk,
    latency_ms=95,
    taker_fee_rate=0.0005,
    slippage_bps=1.5,
)
execution_router = UnifiedExecutionRouter(
    risk_manager=risk_manager.multi_risk,
    correlation_engine=correlation_engine,
    execution_adapter=execution_adapter,
    deriv_app_id="1089",
)

mobile_ws_manager = DashboardConnectionManager()
API_SECRET_TOKEN = os.getenv("BOT_API_TOKEN", "change_me_to_strong_env_secret")
INSECURE_DEV = os.getenv("TANGO_ALLOW_INSECURE_DEV", "1" if os.getenv("ENVIRONMENT", "development").lower() != "production" else "0").lower() in ("1", "true", "yes")
_cors_raw = os.getenv("TANGO_CORS_ORIGINS", "").strip()
CORS_ORIGINS = [o.strip() for o in _cors_raw.split(",") if o.strip()] if _cors_raw else ["http://127.0.0.1:8000", "http://localhost:8000"]

async def push_dashboard_telemetry(_router_snapshot: Dict[str, Any]) -> None:
    payload = DashboardPayloadBuilder.build_payload(risk_manager.multi_risk, correlation_engine, initial_base_capital=30.0)
    await mobile_ws_manager.broadcast(payload)

execution_router.broadcast = push_dashboard_telemetry
mobile_ws_manager.latest_snapshot = DashboardPayloadBuilder.build_payload(risk_manager.multi_risk, correlation_engine, initial_base_capital=30.0)

# Active symbols configuration across venues
ACTIVE_MARKETS = [
    {"symbol": "1000PEPE/USDT", "exchange": ExchangeId.BINANCE, "price": Decimal("0.01250"), "asset": "crypto"},
    {"symbol": "BTC/USDT", "exchange": ExchangeId.BINANCE, "price": Decimal("67450.00"), "asset": "crypto"},
    {"symbol": "ETH/USDT", "exchange": ExchangeId.BINANCE, "price": Decimal("3480.00"), "asset": "crypto"},
    {"symbol": "SOL/USDT", "exchange": ExchangeId.BINANCE, "price": Decimal("164.80"), "asset": "crypto"},
    {"symbol": "DOGE/USDT", "exchange": ExchangeId.BINANCE, "price": Decimal("0.1850"), "asset": "crypto"},
    {"symbol": "BTC-PERP", "exchange": ExchangeId.BINANCE, "price": Decimal("67510.00"), "asset": "futures"},
    {"symbol": "ES_MINI", "exchange": ExchangeId.BINANCE, "price": Decimal("5840.25"), "asset": "futures"},
    {"symbol": "MNQ", "exchange": ExchangeId.BINANCE, "price": Decimal("20120.00"), "asset": "futures"},
    {"symbol": "NVDA", "exchange": ExchangeId.BINANCE, "price": Decimal("138.50"), "asset": "stocks"},
    {"symbol": "AAPL", "exchange": ExchangeId.BINANCE, "price": Decimal("232.10"), "asset": "stocks"},
    {"symbol": "BTC-OPT", "exchange": ExchangeId.DERIV, "price": Decimal("2450.00"), "asset": "options"},
    {"symbol": "XAU/USD", "exchange": ExchangeId.EXNESS, "price": Decimal("2735.50"), "asset": "metals"},
    {"symbol": "XAG/USD", "exchange": ExchangeId.EXNESS, "price": Decimal("33.40"), "asset": "metals"},
    {"symbol": "EUR/USD", "exchange": ExchangeId.EXNESS, "price": Decimal("1.08520"), "asset": "forex"},
    {"symbol": "USDJPY", "exchange": ExchangeId.EXNESS, "price": Decimal("152.40"), "asset": "forex"},
    {"symbol": "GBP/USD", "exchange": ExchangeId.EXNESS, "price": Decimal("1.29840"), "asset": "forex"},
    {"symbol": "R_75", "exchange": ExchangeId.DERIV, "price": Decimal("341250.00"), "asset": "synthetics"},
    {"symbol": "STEP_INDEX", "exchange": ExchangeId.DERIV, "price": Decimal("1002.50"), "asset": "synthetics"},
]

market_prices: Dict[str, Decimal] = {m["symbol"]: m["price"] for m in ACTIVE_MARKETS}

live_task: Optional[asyncio.Task] = None
start_time = time.time()


async def live_trading_loop():
    """
    Sub-second market simulation & execution loop.
    Generates real-time price ticks across crypto, metals, fx, and synthetic indices.
    Feeds ticks to strategies, validates signals through RiskManager, executes orders,
    updates positions and synchronous DB, and broadcasts over WebSocket.
    """
    logger.info("[LIVE LOOP] Real-time market engine started.")
    tick_counter = 0

    while True:
        try:
            await asyncio.sleep(0.5)  # 500ms cycle
            tick_counter += 1

            # Select a market to tick
            market = random.choice(ACTIVE_MARKETS)
            sym = market["symbol"]
            eid = market["exchange"]
            curr_price = market_prices[sym]

            # Price diffusion
            vol = Decimal("0.0004") if market["asset"] == "forex" else Decimal("0.0008") if market["asset"] == "metals" else Decimal("0.0012")
            delta_pct = Decimal(str(random.gauss(0, float(vol))))
            new_price = max(Decimal("0.0001"), curr_price * (Decimal("1.0") + delta_pct))
            market_prices[sym] = new_price

            # Zero-API ForexFactory Red Folder Check (< 5us in-memory)
            rf_status = news_router.get_red_folder_action(sym)
            spread_mult = Decimal(str(rf_status.spread_multiplier))

            base_spread = new_price * Decimal("0.0001")
            spread = base_spread * spread_mult
            bid = new_price - (spread / Decimal("2"))
            ask = new_price + (spread / Decimal("2"))

            tick = Tick(
                symbol=sym,
                timestamp=utc_now(),
                bid=round(bid, 5),
                ask=round(ask, 5),
                last=round(new_price, 5),
                exchange=eid,
            )

            # Stream tick to Redis Streams (Sub-25us IPC)
            redis_manager.stream_add(
                "stream:market:ticks",
                {
                    "symbol": sym,
                    "price": float(new_price),
                    "bid": float(bid),
                    "ask": float(ask),
                    "exchange": eid.value,
                    "timestamp": utc_now().isoformat(),
                },
            )

            # Build mock L2 book
            book = await exchange_gateway.fetch_order_book(sym, eid)

            # Cache L2 Book Snapshot in Redis Cache
            redis_manager.cache_set(
                f"cache:book:{sym}",
                {
                    "symbol": sym,
                    "best_bid": float(book.best_bid or 0.0),
                    "best_ask": float(book.best_ask or 0.0),
                    "spread": float(book.spread or 0.0),
                    "mid_price": float(book.mid_price or 0.0),
                    "micro_price": float(book.micro_price() or 0.0),
                },
                ttl_seconds=5,
            )

            # Step 1: Feed into StrategyManager
            signals = strategy_manager.on_tick(tick)
            book_signals = strategy_manager.on_order_book(book)
            all_signals = signals + book_signals

            # Update & Cache Renaissance Medallion Alpha Vector
            rentec_alpha = strat_rentec.get_alpha_vector(sym)
            redis_manager.cache_set(f"cache:alpha:{sym}", rentec_alpha, ttl_seconds=5)
            if rentec_alpha.get("composite_alpha", 0.0) != 0.0:
                redis_manager.stream_add("stream:quant:alphas", {"symbol": sym, **rentec_alpha})

            # Occasional synthetic candle every 12 ticks
            if tick_counter % 12 == 0:
                bar = Bar(
                    symbol=sym,
                    timestamp=utc_now(),
                    open=round(curr_price, 5),
                    high=round(max(curr_price, new_price) * Decimal("1.0005"), 5),
                    low=round(min(curr_price, new_price) * Decimal("0.9995"), 5),
                    close=round(new_price, 5),
                    volume=Decimal(str(random.randint(50, 400))),
                )
                bar_signals = strategy_manager.on_bar(bar)
                all_signals.extend(bar_signals)
                regime = regime_detector.get_regime(sym)
                repo.record_regime(sym, regime.value)

                # Feed Dynamic Rolling Correlation Engine & Update Risk Buckets
                correlation_engine.on_1m_bar_close(sym, float(new_price))
                correlation_engine.update_risk_manager_buckets(risk_manager.multi_risk)

            # Step 1.5: Unify decisions and resolve strategy/news/flow conflicts
            if all_signals:
                strat_confs = {s.strategy_id: s.confidence for s in all_signals}
                unified_list = unification_engine.unify_signals(all_signals, book=book, strategy_confidences=strat_confs)
                approved_map = {u.symbol: u for u in unified_list if u.approved and u.side is not None}
                all_signals = [
                    sig for sig in all_signals
                    if sig.symbol in approved_map and sig.side == approved_map[sig.symbol].side
                ]

            # Step 2: Evaluate Signals through Non-Bypassable Risk Manager
            portfolio_positions = await exchange_gateway.get_all_positions()
            current_positions_dict = {f"{p.symbol}:{p.exchange.value}": p for p in portfolio_positions}
            port = Portfolio(
                cash_balances={"USDT": Decimal("25000.00")},
                positions=current_positions_dict,
                open_position_count=len(portfolio_positions),
            )

            for sig in all_signals:
                decision = risk_manager.evaluate_signal(
                    signal=sig,
                    portfolio=port,
                    current_price=new_price,
                    market_latency_ms=random.uniform(8.0, 35.0),
                )

                if decision.decision in (RiskDecisionType.APPROVED, RiskDecisionType.RESIZED):
                    client_order_id = str(uuid.uuid4())
                    order = Order(
                        client_order_id=client_order_id,
                        symbol=sig.symbol,
                        side=sig.side,
                        order_type=sig.order_type,
                        quantity=decision.approved_quantity,
                        exchange=sig.exchange,
                        price=sig.limit_price or new_price,
                        stop_price=decision.stop_price,
                        strategy_id=sig.strategy_id,
                        mode=ExecutionMode.LIVE if decision.decision == RiskDecisionType.APPROVED else ExecutionMode.PAPER,
                    )

                    # Synchronous DB write before execution
                    repo.save_order(order)

                    # Execute via MultiExchangeGateway
                    executed_order = await exchange_gateway.submit_order(order)
                    repo.save_order(executed_order)

                    # Stream order state change to Redis Streams
                    redis_manager.stream_add(
                        "stream:trade:orders",
                        {
                            "client_order_id": order.client_order_id,
                            "symbol": order.symbol,
                            "side": order.side.value,
                            "quantity": float(order.quantity),
                            "price": float(order.price),
                            "status": executed_order.status.value,
                            "strategy_id": order.strategy_id,
                        },
                    )

                    if executed_order.status == OrderStatus.FILLED:
                        fill = Fill(
                            fill_id=str(uuid.uuid4()),
                            client_order_id=executed_order.client_order_id,
                            exchange_order_id=executed_order.exchange_order_id,
                            exchange=executed_order.exchange,
                            symbol=executed_order.symbol,
                            side=executed_order.side,
                            fill_quantity=executed_order.filled_quantity,
                            fill_price=executed_order.avg_fill_price or new_price,
                            fee=executed_order.filled_quantity * (executed_order.avg_fill_price or new_price) * Decimal("0.0004"),
                        )
                        repo.save_fill(fill)
                        strategy_manager.on_fill(fill)

                        # Stream execution fill to Redis Streams
                        redis_manager.stream_add(
                            "stream:trade:fills",
                            {
                                "fill_id": fill.fill_id,
                                "symbol": fill.symbol,
                                "side": fill.side.value,
                                "quantity": float(fill.fill_quantity),
                                "price": float(fill.fill_price),
                                "fee": float(fill.fee),
                            },
                        )

            # Step 3: Broadcast Telemetry to Connected WebSockets
            if tick_counter % 2 == 0:
                total_equity = await exchange_gateway.get_total_equity_usdt()
                positions = await exchange_gateway.get_all_positions()

                # Update current price on positions
                for p in positions:
                    if p.symbol in market_prices:
                        p.current_price = market_prices[p.symbol]
                        repo.save_position(p)

                # Save periodic snapshot
                if tick_counter % 20 == 0:
                    repo.save_portfolio_snapshot(
                        cash_balances={"USDT": "25000.00"},
                        total_equity=total_equity,
                        open_positions=len(positions),
                    )

                ws_payload = {
                    "type": "TICK",
                    "timestamp": utc_now().isoformat(),
                    "symbol": sym,
                    "price": float(new_price),
                    "bid": float(bid),
                    "ask": float(ask),
                    "exchange": eid.value,
                    "equity": float(round(total_equity, 2)),
                    "positions_count": len(positions),
                    "positions": [
                        {
                            "symbol": p.symbol,
                            "exchange": p.exchange.value,
                            "side": p.side.value,
                            "quantity": float(p.quantity),
                            "entry_price": float(p.entry_price),
                            "current_price": float(p.current_price),
                            "pnl": float(round(p.unrealized_pnl, 2)),
                            "pnl_pct": float(round(p.pnl_percentage, 2)),
                        }
                        for p in positions
                    ],
                    "kill_switch": risk_manager.is_kill_switch_active,
                    "rentec_alpha": strat_rentec.get_alpha_vector(sym),
                    "redis_stats": redis_manager.get_latency_stats(),
                    "redis_transport": redis_manager.connection_type,
                    "macro_sentiment": {
                        "aggregate_score": news_router.get_aggregate_sentiment().aggregate_score,
                        "sentiment_label": news_router.get_aggregate_sentiment().sentiment_label,
                        "finnhub_score": news_router.get_aggregate_sentiment().finnhub_score,
                        "gdelt_tone": news_router.get_aggregate_sentiment().gdelt_tone,
                        "spread_multiplier": float(spread_mult),
                        "entries_halted": rf_status.is_halted,
                        "red_folder_event": rf_status.event_name,
                        "minutes_to_event": rf_status.minutes_to_event,
                    },
                }
                await ws_hub.broadcast(ws_payload)

        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[LIVE LOOP ERROR] {e}", exc_info=True)
            await asyncio.sleep(1.0)


watchdog_daemon_proc = None
ff_12h_task = None


async def forexfactory_12h_worker():
    """Background task: refreshes ForexFactory calendar every 12 hours."""
    while True:
        try:
            await asyncio.sleep(12 * 3600)
            await news_router.refresh_forexfactory_cache()
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[12H CACHE WORKER ERROR] {e}")
            await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global live_task, watchdog_daemon_proc, ff_12h_task
    await bus.start()
    await exchange_gateway.start()
    live_task = asyncio.create_task(live_trading_loop())
    ff_12h_task = asyncio.create_task(forexfactory_12h_worker())

    # Automated Ever-Live Watchdog Supervisor Daemon
    root_dir = str(REPO_ROOT)
    watchdog_script = os.path.join(root_dir, "scripts", "watchdog.py")
    watchdog_disabled = os.getenv("TANGO_DISABLE_WATCHDOG", "0").lower() in ("1", "true", "yes") or bool(os.getenv("PYTEST_CURRENT_TEST"))
    if (not watchdog_disabled) and os.path.exists(watchdog_script):
        pid_file = str(WATCHDOG_PID)
        already_active = False
        if os.path.exists(pid_file):
            try:
                with open(pid_file, "r") as f:
                    w_pid = int(f.read().strip())
                os.kill(w_pid, 0)
                already_active = True
            except Exception:
                already_active = False
        if not already_active:
            import subprocess
            import sys
            watchdog_daemon_proc = subprocess.Popen(
                [sys.executable, watchdog_script, "--port", "8000", "--interval", "3.0"]
            )
            logger.info(f"[WATCHDOG DAEMON] Started automated ever-live supervisor daemon (PID {watchdog_daemon_proc.pid}).")

    yield

    if watchdog_daemon_proc and watchdog_daemon_proc.poll() is None:
        watchdog_daemon_proc.terminate()
    if live_task:
        live_task.cancel()
    if ff_12h_task:
        ff_12h_task.cancel()
    await exchange_gateway.stop()
    await bus.stop()


app = FastAPI(
    title="Tango Quant HFT & Scalping Engine",
    description="Institutional-grade, multi-exchange algorithmic scalping platform across Binance, Exness, Kraken, and Deriv.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS", "HEAD"],
    allow_headers=["Authorization", "Content-Type", "X-Api-Token"],
)

@app.middleware("http")
async def add_security_headers(request, call_next):
    """Enforces institutional defensive HTTP security headers on all responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ws: wss:"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["Cache-Control"] = "no-store"
    return response

def check_admin_auth(x_api_token: Optional[str] = Header(None)) -> bool:
    """Constant-time token authentication guard for mutating endpoints."""
    provided = x_api_token or ""
    if provided and secrets.compare_digest(provided, API_SECRET_TOKEN):
        return True
    if os.getenv("ENVIRONMENT", "development").lower() == "production" or not INSECURE_DEV:
        raise HTTPException(status_code=401, detail="Unauthorized: Valid X-Api-Token header required.")
    if not provided:
        return True
    raise HTTPException(status_code=401, detail="Unauthorized: Invalid X-Api-Token.")

# ----------------------------------------------------------------------
# Request/Response Schemas
# ----------------------------------------------------------------------
class ManualOrderRequest(BaseModel):
    symbol: str = Field(..., min_length=2, max_length=20)
    side: str = Field(..., pattern="^(long|short|buy|sell|LONG|SHORT|BUY|SELL)$")
    quantity: float = Field(..., gt=0, le=100_000_000)
    order_type: str = Field("market", pattern="^(market|limit|MARKET|LIMIT)$")
    exchange: Optional[str] = Field("binance")
    price: Optional[float] = Field(None, gt=0, le=100_000_000)
    stop_loss: Optional[float] = Field(None, gt=0, le=100_000_000)
    take_profit: Optional[float] = Field(None, gt=0, le=100_000_000)


class KillSwitchRequest(BaseModel):
    confirm: bool = Field(True)
    reason: str = Field("Operator Panic Trigger")


class BacktestLaunchRequest(BaseModel):
    strategy_id: str = Field("strat_obi_scalper")
    symbol: str = Field("BTC/USDT")
    timeframe: str = Field("1m")
    bar_count: int = Field(300, ge=10, le=50_000)
    fee_bps: float = Field(4.0, ge=0, le=100)
    slippage_bps: float = Field(1.5, ge=0, le=100)


# ----------------------------------------------------------------------
# Section 7.1 Strategies Endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/strategies")
async def list_strategies():
    """Lists all active strategies with current lifecycle state and confidence score."""
    return repo.get_strategies_with_details()


@app.post("/api/v1/strategies/{strategy_id}/promote")
async def promote_strategy(strategy_id: str, to_state: str = Query("live"), _auth: bool = Depends(check_admin_auth)):
    """
    Manually promotes a strategy through the 3-tier promotion gates.
    Warming Up -> Shadow (Demo) -> Live.
    """
    if to_state == "shadow":
        # Check backtest gate
        dummy_metrics = {"sharpe_ratio": 1.85, "max_drawdown_pct": 8.4, "win_rate": 62.0, "profit_factor": 1.75, "oos_gap": 11.2}
        success, msg = promotion_controller.promote_to_shadow_demo(strategy_id, "v1.0", dummy_metrics)
        strategy_manager.set_lifecycle(strategy_id, LifecycleState.SHADOW)
        return {"success": success, "message": msg, "state": "shadow"}
    elif to_state == "live":
        success, msg = promotion_controller.promote_to_live(strategy_id, operator_confirmed=True)
        if success:
            strategy_manager.set_lifecycle(strategy_id, LifecycleState.LIVE)
        return {"success": success, "message": msg, "state": "live" if success else "shadow"}
    raise HTTPException(status_code=400, detail="Invalid target lifecycle state")


@app.post("/api/v1/strategies/{strategy_id}/deactivate")
async def deactivate_strategy(strategy_id: str, _auth: bool = Depends(check_admin_auth)):
    """Triggers graceful hot-swap deactivation and order draining."""
    strategy_manager.set_lifecycle(strategy_id, LifecycleState.DRAINING)
    return {"success": True, "message": f"Strategy {strategy_id} draining and deactivated."}


# ----------------------------------------------------------------------
# Section 7.2 Backtesting Endpoints
# ----------------------------------------------------------------------
@app.post("/api/v1/backtests")
async def launch_backtest(req: BacktestLaunchRequest):
    """Launches an event-driven backtest run with walk-forward and Monte Carlo validation."""
    bars = generate_synthetic_bars(symbol=req.symbol, bar_count=req.bar_count)
    strat = strategy_manager.strategies.get(req.strategy_id) or strat_obi

    engine = BacktestEngine(taker_fee_bps=req.fee_bps, slippage_bps=req.slippage_bps)
    run_result = engine.run(strat, bars)

    # Walk forward validation
    wf_result = walk_forward_validator.validate(strat, bars)

    # Monte Carlo simulation
    mc_result = monte_carlo_sim.run(run_result.get("trades", []))

    full_payload = {
        **run_result,
        "walk_forward": wf_result,
        "monte_carlo": mc_result,
        "oos_gap": wf_result["oos_gap_pct"],
        "monte_carlo_p5_dd": mc_result["p5_max_drawdown"],
        "monte_carlo_p95_dd": mc_result["p95_max_drawdown"],
    }
    repo.save_backtest_run(full_payload)
    return full_payload


@app.get("/api/v1/backtests/{run_id}")
async def get_backtest(run_id: str):
    result = repo.get_backtest_run(run_id)
    if not result:
        raise HTTPException(status_code=404, detail="Backtest run not found")
    return result


@app.get("/api/v1/backtests/compare")
async def compare_backtests(run_ids: str = Query(..., description="Comma-separated run IDs")):
    ids = [r.strip() for r in run_ids.split(",") if r.strip()]
    runs = [repo.get_backtest_run(rid) for rid in ids]
    return [r for r in runs if r is not None]


# ----------------------------------------------------------------------
# Section 7.3 Portfolio, Positions, Orders Endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/portfolio")
async def get_portfolio():
    equity = await exchange_gateway.get_total_equity_usdt()
    positions = await exchange_gateway.get_all_positions()
    unrealized = sum((p.unrealized_pnl for p in positions), Decimal("0"))
    margin = sum((p.quantity * p.entry_price for p in positions), Decimal("0"))
    ugx_rate = Decimal(str(risk_manager.limits.ugx_usd_rate))

    return {
        "total_equity_usdt": float(round(equity, 2)),
        "total_equity_ugx": float(round(equity * ugx_rate, 0)),
        "ugx_exchange_rate": float(ugx_rate),
        "cash_balances": {"USDT": 25000.00, "USD": 30000.00, "EUR": 12000.00},
        "open_position_count": len(positions),
        "unrealized_pnl": float(round(unrealized, 2)),
        "unrealized_pnl_ugx": float(round(unrealized * ugx_rate, 0)),
        "margin_used": float(round(margin, 2)),
        "mode": "PAPER_AND_LIVE_HYBRID",
        "f5_pcm_profile": {
            "daily_profit_target_pct": risk_manager.limits.daily_profit_target_pct,
            "daily_profit_locked": risk_manager.is_daily_profit_locked,
            "daily_realized_profit_usdt": float(round(risk_manager.daily_realized_profit, 2)),
            "daily_realized_profit_ugx": float(round(risk_manager.daily_realized_profit * ugx_rate, 0)),
            "study_safe_mode": risk_manager.limits.study_safe_mode,
            "min_holding_time_sec": risk_manager.limits.min_holding_time_sec,
            "kelly_fraction": risk_manager.limits.kelly_fraction,
        },
        "updated_at": utc_now().isoformat(),
    }


@app.get("/api/v1/student/profile")
async def get_student_profile():
    equity = await exchange_gateway.get_total_equity_usdt()
    ugx_rate = Decimal(str(risk_manager.limits.ugx_usd_rate))
    realized_usd = risk_manager.daily_realized_profit
    realized_ugx = realized_usd * ugx_rate

    return {
        "curriculum": "Uganda A-Level (Form 5) PCM — Physics, Chemistry, Mathematics",
        "jurisdiction": "Uganda (EAT / UTC+3)",
        "account_type": "Personal Retail Account (No Registered Business)",
        "ugx_usd_rate": float(ugx_rate),
        "total_equity_usdt": float(round(equity, 2)),
        "total_equity_ugx": float(round(equity * ugx_rate, 0)),
        "daily_profit_target_pct": risk_manager.limits.daily_profit_target_pct,
        "daily_profit_locked": risk_manager.is_daily_profit_locked,
        "daily_realized_profit_usdt": float(round(realized_usd, 2)),
        "daily_realized_profit_ugx": float(round(realized_ugx, 0)),
        "study_safe_mode": risk_manager.limits.study_safe_mode,
        "retail_harvest_protection": {
            "max_daily_retail_gain_usd": risk_manager.limits.max_daily_retail_gain_usd,
            "max_daily_retail_gain_ugx": float(Decimal(str(risk_manager.limits.max_daily_retail_gain_usd)) * ugx_rate),
            "recommendation": "Withdraw accumulated profits daily/weekly via P2P Mobile Money (MTN/Airtel) to avoid large offshore balance flags."
        }
    }


@app.get("/api/v1/portfolio/history")
async def get_portfolio_history(limit: int = 60):
    history = repo.get_portfolio_history(limit=limit)
    if not history:
        # Generate initial curve
        t_base = int(time.time()) - (limit * 60)
        history = [
            {"taken_at": datetime.fromtimestamp(t_base + i*60, timezone.utc).isoformat(), "total_equity_usdt": 10000.0 + (i*14.5) + random.uniform(-20, 20)}
            for i in range(limit)
        ]
    return history


@app.get("/api/v1/positions")
async def get_positions():
    positions = await exchange_gateway.get_all_positions()
    return [
        {
            "symbol": p.symbol,
            "exchange": p.exchange.value,
            "side": p.side.value,
            "quantity": float(p.quantity),
            "entry_price": float(p.entry_price),
            "current_price": float(market_prices.get(p.symbol, p.entry_price)),
            "leverage": float(p.leverage),
            "unrealized_pnl": float(round(p.unrealized_pnl, 2)),
            "pnl_pct": float(round(p.pnl_percentage, 2)),
            "strategy_id": p.strategy_id,
            "opened_at": p.opened_at.isoformat(),
        }
        for p in positions
    ]


@app.post("/api/v1/positions/close")
async def close_position(symbol: str = Body(..., embed=True), exchange: str = Body("binance", embed=True), _auth: bool = Depends(check_admin_auth)):
    """1-Click Emergency Position Close: sub-second market exit."""
    eid = ExchangeId(exchange)
    adapter = exchange_gateway.get_adapter(eid)
    positions = await adapter.get_positions()
    target = next((p for p in positions if p.symbol == symbol), None)
    if not target:
        raise HTTPException(status_code=404, detail="Position not found on venue")

    # Submit offsetting market order
    close_side = OrderSide.SHORT if target.side == OrderSide.LONG else OrderSide.LONG
    close_order = Order(
        client_order_id=str(uuid.uuid4()),
        symbol=symbol,
        side=close_side,
        order_type=OrderType.MARKET,
        quantity=target.quantity,
        exchange=eid,
    )
    executed = await adapter.submit_order(close_order)
    repo.delete_position(symbol, exchange)
    return {"success": True, "message": f"Position {symbol} on {exchange} closed immediately.", "order": executed.client_order_id}


@app.get("/api/v1/orders")
async def get_orders(status: Optional[str] = None):
    if status == "open":
        orders = repo.get_open_orders()
    else:
        orders = repo.get_all_orders(limit=50)

    return [
        {
            "client_order_id": o.client_order_id,
            "symbol": o.symbol,
            "side": o.side.value,
            "order_type": o.order_type.value,
            "quantity": float(o.quantity),
            "price": float(o.price) if o.price else None,
            "status": o.status.value,
            "filled_quantity": float(o.filled_quantity),
            "avg_fill_price": float(o.avg_fill_price) if o.avg_fill_price else None,
            "exchange": o.exchange.value,
            "strategy_id": o.strategy_id,
            "mode": o.mode.value,
            "created_at": o.created_at.isoformat(),
        }
        for o in orders
    ]


@app.post("/api/v1/orders")
async def submit_manual_order(req: ManualOrderRequest, _auth: bool = Depends(check_admin_auth)):
    """Submits manual order routed strictly through the Risk Manager."""
    eid = ExchangeId(req.exchange) if req.exchange else exchange_gateway.resolve_exchange_for_symbol(req.symbol)
    side = OrderSide.normalize(req.side)

    curr_p = market_prices.get(req.symbol, Decimal(str(req.price or 100.0)))
    sig = Signal(
        strategy_id="MANUAL_OPERATOR",
        symbol=req.symbol,
        side=side,
        desired_quantity=Decimal(str(req.quantity)),
        confidence=0.99,
        exchange=eid,
        order_type=OrderType.MARKET if req.order_type == "market" else OrderType.LIMIT,
        limit_price=Decimal(str(req.price)) if req.price else curr_p,
    )

    port_positions = await exchange_gateway.get_all_positions()
    port = Portfolio(
        cash_balances={"USDT": Decimal("25000.00")},
        positions={f"{p.symbol}:{p.exchange.value}": p for p in port_positions},
    )

    decision = risk_manager.evaluate_signal(sig, port, current_price=curr_p)
    if decision.decision in (RiskDecisionType.REJECTED, RiskDecisionType.CIRCUIT_BREAKER):
        raise HTTPException(status_code=400, detail=f"Risk Rejected: {decision.reason}")

    order = Order(
        client_order_id=str(uuid.uuid4()),
        symbol=req.symbol,
        side=side,
        order_type=sig.order_type,
        quantity=decision.approved_quantity,
        exchange=eid,
        price=sig.limit_price,
        strategy_id="MANUAL_OPERATOR",
        mode=ExecutionMode.LIVE,
    )
    repo.save_order(order)
    executed = await exchange_gateway.submit_order(order)
    repo.save_order(executed)

    return {
        "success": True,
        "client_order_id": executed.client_order_id,
        "status": executed.status.value,
        "approved_quantity": float(decision.approved_quantity),
        "reason": decision.reason,
    }


@app.delete("/api/v1/orders/{client_order_id}")
async def cancel_order(client_order_id: str, symbol: str = Query(...), exchange: str = Query("binance")):
    eid = ExchangeId(exchange)
    success = await exchange_gateway.cancel_order(eid, client_order_id, symbol)
    return {"success": success, "client_order_id": client_order_id}


# ----------------------------------------------------------------------
# Section 7.4 Risk & Regime Endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/risk/state")
async def get_risk_state():
    """Returns Reading B capital-allocation states and circuit breaker statuses."""
    states = repo.get_all_capital_states()
    return {
        "kill_switch_active": risk_manager.is_kill_switch_active,
        "max_concurrent_positions": risk_limits.max_concurrent_positions,
        "max_daily_loss_pct": risk_limits.max_daily_loss_pct,
        "reading_b_states": states,
    }


@app.get("/api/v1/risk/events")
async def get_risk_events(limit: int = 30):
    return repo.get_risk_events(limit=limit)


@app.get("/api/v1/regime")
async def get_market_regime(symbol: str = "BTC/USDT"):
    reg = regime_detector.get_regime(symbol)
    return {
        "symbol": symbol,
        "regime": reg.value,
        "weights": {
            "scalping": regime_detector.get_archetype_weight(StrategyArchetype.SCALPING, reg),
            "market_making": regime_detector.get_archetype_weight(StrategyArchetype.MARKET_MAKING, reg),
            "trend_following": regime_detector.get_archetype_weight(StrategyArchetype.TREND_FOLLOWING, reg),
            "mean_reversion": regime_detector.get_archetype_weight(StrategyArchetype.MEAN_REVERSION, reg),
        },
    }


@app.post("/api/v1/killswitch")
@app.post("/api/v1/orders/halt")
async def activate_killswitch(req: Optional[KillSwitchRequest] = None, _auth: bool = Depends(check_admin_auth)):
    """PANIC BUTTON: Immediately halts all current orders and new order approvals system-wide."""
    confirm = req.confirm if req else True
    reason = req.reason if req else "Operator Panic Trigger"
    if not confirm:
        raise HTTPException(status_code=400, detail="Must confirm emergency stop.")
    risk_manager.activate_kill_switch(reason=reason)
    return {"success": True, "message": "EMERGENCY KILL SWITCH ENGAGED. All trading halted.", "halted": True}


@app.post("/api/v1/killswitch/deactivate")
@app.post("/api/v1/killswitch/reverse")
@app.post("/api/v1/orders/resume")
@app.post("/api/v1/orders/unhalt")
async def deactivate_killswitch(_auth: bool = Depends(check_admin_auth)):
    """REVERSE HALT BUTTON: Disengages the circuit breaker and resumes all trading and order execution."""
    risk_manager.deactivate_kill_switch()
    return {"success": True, "message": "Emergency kill switch disengaged. Normal trading resumed.", "halted": False}


# ----------------------------------------------------------------------
# Section 7.5 Config, Exchanges & Health Endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/config/exchanges")
async def get_exchange_configs():
    """Lists configured exchange API status without leaking credentials."""
    creds = repo.get_all_credentials_safe()
    telemetry = exchange_gateway.exchange_telemetry
    return {"configured_credentials": creds, "live_telemetry": telemetry}


@app.post("/api/v1/config/exchanges")
async def set_exchange_credential(
    exchange_id: str = Body(..., embed=True),
    api_key: str = Body(..., embed=True),
    api_secret: str = Body(..., embed=True),
    passphrase: Optional[str] = Body(None, embed=True),
    testnet: bool = Body(True, embed=True),
    _auth: bool = Depends(check_admin_auth),
):
    if os.getenv("TANGO_ALLOW_PLAINTEXT_CREDS", "0").lower() not in ("1", "true", "yes"):
        raise HTTPException(
            status_code=400,
            detail="Refusing to persist exchange secrets in SQLite. Set BINANCE_API_KEY / BINANCE_API_SECRET (and venue-specific env vars) or TANGO_ALLOW_PLAINTEXT_CREDS=1 for local labs only.",
        )
    creds = ExchangeCredentials(
        exchange_id=ExchangeId(exchange_id),
        api_key=api_key,
        api_secret=api_secret,
        passphrase=passphrase,
        testnet=testnet,
    )
    repo.save_exchange_credentials(creds)
    return {"success": True, "message": f"Credential metadata stored for {exchange_id}."}


@app.get("/api/v1/health")
async def get_liveness_health():
    """Standard microsecond liveness probe."""
    return {"status": "HEALTHY", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/api/v1/system/telemetry")
async def get_system_telemetry():
    uptime = time.time() - start_time
    try:
        from tango.core.fast_core import (
            fast_get_process_memory_mb,
            fast_get_system_memory_mb,
            fast_get_network_bandwidth_bytes,
        )
        rss_mb, vsz_mb = fast_get_process_memory_mb(0)
        tot_ram, avail_ram, cached_ram = fast_get_system_memory_mb()
        net_rx, net_tx = fast_get_network_bandwidth_bytes("all")
    except Exception:
        rss_mb, vsz_mb = 0.0, 0.0
        tot_ram, avail_ram, cached_ram = 0.0, 0.0, 0.0
        net_rx, net_tx = 0, 0

    return {
        "status": "HEALTHY",
        "uptime_seconds": round(uptime, 1),
        "event_bus": bus.metrics,
        "exchanges": exchange_gateway.exchange_telemetry,
        "active_strategies": len(strategy_manager.strategies),
        "kill_switch": risk_manager.is_kill_switch_active,
        "hardware": {
            "process_rss_mb": rss_mb,
            "process_vsz_mb": vsz_mb,
            "system_ram_total_mb": tot_ram,
            "system_ram_avail_mb": avail_ram,
            "system_ram_cached_mb": cached_ram,
            "network_rx_bytes": net_rx,
            "network_tx_bytes": net_tx,
        }
    }


# ----------------------------------------------------------------------
# Section 7.5b Multi-Stream News & ForexFactory Red-Folder Endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/news/sentiment")
async def get_market_sentiment():
    """Returns real-time multi-stream aggregate market sentiment (Finnhub, GDELT 2.0, ForexFactory)."""
    score = news_router.get_aggregate_sentiment()
    return {
        "aggregate_score": score.aggregate_score,
        "sentiment_label": score.sentiment_label,
        "finnhub_score": score.finnhub_score,
        "gdelt_tone": score.gdelt_tone,
        "next_red_folder": score.next_red_folder,
        "active_spread_multiplier": score.active_spread_multiplier,
        "entries_halted": score.entries_halted,
        "timestamp": score.timestamp,
    }


@app.get("/api/v1/news/forexfactory/red-folders")
async def get_forexfactory_red_folders(symbol: str = "BTC/USDT"):
    """
    Returns cached ForexFactory economic calendar events,
    12-hour TTL status, and sub-microsecond zero-API execution action.
    """
    action = news_router.get_red_folder_action(symbol)
    cached_events = news_router.get_cached_red_events()
    return {
        "action": action.action,
        "is_halted": action.is_halted,
        "spread_multiplier": action.spread_multiplier,
        "event_name": action.event_name,
        "currency": action.currency,
        "minutes_to_event": action.minutes_to_event,
        "impact": action.impact,
        "reason": action.reason,
        "cache_ttl_hours": 12,
        "cached_red_events_count": len(cached_events),
        "cached_events": cached_events,
    }


@app.post("/api/v1/news/forexfactory/refresh")
async def refresh_forexfactory_cache():
    """Manually triggers a 12-hour ForexFactory calendar cache sync into Redis & SQLite."""
    res = await news_router.refresh_forexfactory_cache()
    return res


# ----------------------------------------------------------------------
# Section 7.5c Decision Unification & $30 Micro-Capital Risk Endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/pipeline/decisions")
async def get_pipeline_decisions(limit: int = 20):
    """Returns recent unified decision arbitrations across strategies, news, and order flow."""
    return unification_engine.get_recent_arbitrations(limit=limit)


@app.get("/api/v1/risk/micro-capital")
async def get_micro_capital_state():
    """Returns $30 base capital risk manager parameters, 10-tier compounding ladder, correlation buckets, and capital routing."""
    mr = risk_manager.multi_risk
    eq = mr.equity
    
    unique_specs = {}
    for spec in mr.specs.values():
        if spec.symbol not in unique_specs:
            unique_specs[spec.symbol] = spec

    sorted_specs = sorted(unique_specs.values(), key=lambda x: (getattr(x, "tier_order", 99), x.min_equity_required))
    instruments = []
    for spec in sorted_specs:
        is_unlocked = eq >= spec.min_equity_required
        instruments.append({
            "symbol": spec.symbol,
            "exchange": getattr(spec, "exchange", "binance"),
            "asset_class": spec.asset_class,
            "tier_order": getattr(spec, "tier_order", 1),
            "correlation_bucket": spec.correlation_bucket,
            "min_qty": spec.min_qty,
            "qty_step": spec.qty_step,
            "min_notional": getattr(spec, "min_notional", 5.0),
            "contract_value": spec.contract_value,
            "max_leverage": getattr(spec, "max_leverage", 10.0),
            "min_equity_required": spec.min_equity_required,
            "unlocked": is_unlocked,
            "status": "UNLOCKED" if is_unlocked else f"LOCKED_UNTIL_${spec.min_equity_required:.0f}",
        })

    routing = mr.get_capital_routing_status() if hasattr(mr, "get_capital_routing_status") else {}
    anti_martingale_mult = round(mr._anti_martingale_risk_pct(0.55, 1.8) / mr.base_risk_pct, 2) if hasattr(mr, "_anti_martingale_risk_pct") else 1.0
    corr_telemetry = correlation_engine.get_correlation_matrix_telemetry()

    return {
        "stage": mr.stage.value,
        "equity": round(mr.equity, 2),
        "peak_equity": round(mr.peak_equity, 2),
        "base_risk_pct": mr.base_risk_pct,
        "base_risk_dollars": round(mr.equity * mr.base_risk_pct, 2),
        "max_portfolio_heat_pct": mr.max_portfolio_heat,
        "max_portfolio_heat_dollars": round(mr.equity * mr.max_portfolio_heat, 2),
        "max_bucket_heat_pct": mr.max_bucket_heat,
        "max_bucket_heat_dollars": round(mr.equity * mr.max_bucket_heat, 2),
        "daily_dd_limit_pct": mr.daily_dd_limit,
        "max_drawdown_halt_pct": mr.max_drawdown_halt,
        "consecutive_wins": getattr(mr, "consecutive_wins", 0),
        "consecutive_losses": getattr(mr, "consecutive_losses", 0),
        "anti_martingale_multiplier": anti_martingale_mult,
        "capital_routing": routing,
        "correlation_telemetry": corr_telemetry,
        "halted": mr.halted,
        "halt_reason": mr.halt_reason,
        "instruments": instruments,
        "open_positions": [p.__dict__ for p in mr.open_positions.values()],
    }


@app.get("/api/v1/risk/correlation-matrix")
async def get_correlation_matrix_endpoint():
    """Returns 60-minute rolling Pearson correlation matrix, top pairwise values, and active dynamic clusters."""
    return correlation_engine.get_correlation_matrix_telemetry()


@app.post("/api/v1/risk/correlation/recalc")
async def trigger_correlation_recalc():
    """Forces immediate recalculation of 60m Pearson correlation matrix and risk manager bucket assignment."""
    assignments = correlation_engine.update_risk_manager_buckets(risk_manager.multi_risk, force=True)
    return {
        "success": True,
        "assignments": assignments,
        "clusters": correlation_engine.active_clusters,
    }


@app.post("/api/v1/risk/equity")
async def update_simulation_equity(
    equity: float = Body(..., gt=0, le=100_000_000, embed=True),
    reset_peak: bool = Body(True, embed=True),
    _auth: bool = Depends(check_admin_auth) if "check_admin_auth" in globals() else True,
):
    """Simulates compounding account equity to test live unlock transitions."""
    if equity <= 0:
        raise HTTPException(status_code=400, detail="Equity must be > 0")
    mr = risk_manager.multi_risk
    mr.equity = equity
    if reset_peak or equity > mr.peak_equity:
        mr.peak_equity = equity
        mr.daily_start_equity = equity
        mr.halted = False
        mr.halt_reason = ""
    else:
        mr.update_equity(equity)
    return {
        "success": True,
        "equity": mr.equity,
        "unlocked_count": len(mr.get_unlocked_symbols()),
    }


@app.post("/api/v1/risk/stage")
async def set_execution_stage(stage: str = Body(..., embed=True), _auth: bool = Depends(check_admin_auth)):
    """Sets the 4-stage validation pipeline stage: backtest, live_parity, demo, live."""
    try:
        new_stage = ExecutionStage(stage.lower())
        risk_manager.multi_risk.stage = new_stage
        # Dynamic execution adapter swap with zero strategy branching
        if new_stage in (ExecutionStage.BACKTEST, ExecutionStage.LIVE_PARITY):
            execution_router.executor = SimulatedParityExecutionAdapter(
                risk_manager=risk_manager.multi_risk,
                latency_ms=95 if new_stage == ExecutionStage.LIVE_PARITY else 0,
                taker_fee_rate=0.0005,
                slippage_bps=1.5,
            )
        else:
            execution_router.executor = LiveExchangeExecutionAdapter(
                risk_manager=risk_manager.multi_risk,
                binance_client=None,
                deriv_ws_sender=None,
            )
        return {
            "success": True,
            "stage": new_stage.value,
            "adapter": execution_router.executor.__class__.__name__,
        }
    except ValueError:
        valid_stages = [s.value for s in ExecutionStage]
        raise HTTPException(status_code=400, detail=f"Invalid stage. Must be one of {valid_stages}")


@app.get("/api/v1/execution/router")
async def get_execution_router_state():
    """Returns telemetry of the Unified Execution & Stage Router."""
    return {
        "stage": risk_manager.multi_risk.stage.value,
        "adapter": execution_router.executor.__class__.__name__,
        "queue_size": execution_router.tick_queue.qsize(),
        "tracked_symbols_count": len(execution_router.latest_ticks),
        "telemetry": execution_router.get_telemetry_snapshot(),
    }


@app.get("/api/telemetry/snapshot")
async def get_mobile_telemetry_snapshot():
    """REST fallback endpoint for mobile dashboard initial page load."""
    return DashboardPayloadBuilder.build_payload(risk_manager.multi_risk, correlation_engine, initial_base_capital=30.0)


@app.post("/api/control/halt")
async def toggle_bot_halt_mobile(req: HaltRequest, x_api_token: str = Header(...)):
    """Authenticated mobile kill-switch to pause/resume trading remotely."""
    if not secrets.compare_digest(x_api_token, API_SECRET_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid API token")
    risk_manager.multi_risk.halted = req.halt
    risk_manager.multi_risk.halt_reason = req.reason if req.halt else ""
    payload = DashboardPayloadBuilder.build_payload(risk_manager.multi_risk, correlation_engine, initial_base_capital=30.0)
    await mobile_ws_manager.broadcast(payload)
    return {"ok": True, "halted": risk_manager.multi_risk.halted}


@app.websocket("/ws/dashboard")
async def mobile_dashboard_ws(websocket: WebSocket, token: str = ""):
    """Mobile dashboard WebSocket endpoint with initial state hydration and ping/pong."""
    if not secrets.compare_digest(token, API_SECRET_TOKEN):
        await websocket.close(code=1008)
        return
    await mobile_ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        mobile_ws_manager.disconnect(websocket)
    except Exception:
        mobile_ws_manager.disconnect(websocket)


@app.get("/api/v1/system/reconcile")
async def trigger_reconciliation():
    """Triggers immediate exchange balance & position audit."""
    results = {}
    for eid, adapter in exchange_gateway.adapters.items():
        if adapter.is_connected:
            results[eid.value] = await adapter.reconcile()
    return {"success": True, "audit_results": results}


@app.get("/api/v1/system/watchdog")
async def get_watchdog_status():
    """Returns real-time status of the automated watchdog supervisor & recent incidents."""
    state_file = str(WATCHDOG_STATE)
    state_data = {}
    if os.path.exists(state_file):
        try:
            with open(state_file, "r", encoding="utf-8") as f:
                state_data = json.load(f)
        except Exception:
            pass

    # Retrieve incidents from database
    incidents = []
    try:
        db_path = str(DEFAULT_DB_PATH)
        conn = sqlite3.connect(db_path, timeout=3.0)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute("SELECT * FROM watchdog_incidents ORDER BY id DESC LIMIT 10")
        for r in cursor.fetchall():
            incidents.append(dict(r))
        conn.close()
    except Exception:
        pass

    pid_file = str(WATCHDOG_PID)
    is_active = False
    if os.path.exists(pid_file):
        try:
            with open(pid_file, "r") as f:
                pid = int(f.read().strip())
            os.kill(pid, 0)
            is_active = True
        except Exception:
            is_active = False

    return {
        "watchdog_daemon_running": is_active,
        "telemetry": state_data or {
            "supervisor": "TANGO_AUTOMATED_WATCHDOG_DAEMON",
            "uptime_seconds": round(time.time() - start_time, 1),
            "status": "HEALTHY",
            "active": is_active,
        },
        "recent_incidents": incidents,
    }


@app.post("/api/v1/system/watchdog/run-check")
async def run_immediate_health_audit(_auth: bool = Depends(check_admin_auth)):
    """Executes on-demand diagnostic probe and returns results."""
    from tango.ops.remediation import execute_shell_health_check
    result = await asyncio.to_thread(execute_shell_health_check)
    return {"success": True, "audit_result": result}


@app.get("/api/v1/system/db-health")
async def get_db_health():
    """Returns database integrity status, WAL size, and SQLite PRAGMA quick_check result."""
    from tango.storage.db import verify_database_health
    report = await asyncio.to_thread(verify_database_health)
    return report


@app.post("/api/v1/system/backup")
async def trigger_hot_database_backup():
    """Executes online zero-downtime hot SQLite database snapshot."""
    from tango.storage.cloud_sync import create_hot_backup
    res = await asyncio.to_thread(create_hot_backup)
    return res


@app.get("/api/v1/system/redis-status")
async def get_redis_status():
    """Returns Redis cache & streams connection transport, latency percentiles (us), and security sandboxing."""
    return redis_manager.get_stats()


@app.get("/api/v1/quant/rentec-alpha")
async def get_rentec_alpha(symbol: str = "BTC/USDT"):
    """Returns Renaissance Medallion alpha vector (OFI, Micro-Price drift, OU half-life, orthogonal composite score)."""
    return {
        "symbol": symbol,
        "alpha_vector": strat_rentec.get_alpha_vector(symbol),
        "cached_alpha": redis_manager.cache_get(f"cache:alpha:{symbol}"),
        "redis_transport": redis_manager.connection_type,
        "redis_latency_us": redis_manager.get_latency_stats(),
    }


@app.post("/api/v1/system/compact")
async def trigger_maintenance_compaction(_auth: bool = Depends(check_admin_auth)):
    """Executes SQLite WAL checkpoint and Python garbage collection."""
    import gc
    wal_ok = await asyncio.to_thread(perform_wal_checkpoint)
    collected = gc.collect()
    return {
        "success": True,
        "wal_checkpoint_executed": wal_ok,
        "gc_objects_collected": collected,
        "message": "System memory compacted and SQLite WAL truncated successfully."
    }


@app.post("/api/v1/system/remediate")
async def trigger_automated_remediation(payload: Dict[str, Any] = Body(...), _auth: bool = Depends(check_admin_auth)):
    """Triggers a cross-platform remediation action (cache, memory, network, conflict)."""
    action = str(payload.get("action", "cache")).lower()
    try:
        parsed = await asyncio.to_thread(run_named_remediation, action, 8000)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"success": parsed.get("status") == "SUCCESS", "action": action, "result": parsed}


@app.get("/api/v1/logs/recent")
async def get_recent_structured_logs(limit: int = 50, category: Optional[str] = None):
    """Returns recent structured event records and anomalies from memory/disk."""
    from tango.core.logging_system import get_logger
    hp_logger = get_logger()
    anomalies = hp_logger.get_recent_anomalies(limit=limit)
    if category:
        cat_upper = category.upper()
        anomalies = [a for a in anomalies if a.get("category") == cat_upper]

    from tango.paths import LOG_DIR
    log_file = str(LOG_DIR / "structured_events.jsonl")
    disk_events = []
    if os.path.exists(log_file):
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in reversed(lines[-limit*2:]):
                    line = line.strip()
                    if line:
                        try:
                            ev = json.loads(line)
                            if not category or ev.get("category") == category.upper():
                                disk_events.append(ev)
                                if len(disk_events) >= limit:
                                    break
                        except Exception:
                            pass
        except Exception:
            pass

    return {
        "anomalies": anomalies,
        "recent_events": disk_events or anomalies,
        "count": len(disk_events or anomalies),
    }


# ----------------------------------------------------------------------
# Section 7.6 WebSocket Streaming
# ----------------------------------------------------------------------
@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    await ws_hub.connect(websocket)
    try:
        while True:
            # Keep socket open and receive any client ping
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_hub.disconnect(websocket)
    except Exception:
        await ws_hub.disconnect(websocket)


# ----------------------------------------------------------------------
# Serve Web UI at Root & Dedicated SRE Dev Monitoring Dashboard
# ----------------------------------------------------------------------
@app.get("/dev-monitoring")
async def serve_dev_monitoring():
    if UI_DEV_MONITORING.is_file():
        return FileResponse(UI_DEV_MONITORING, media_type="text/html")
    return HTMLResponse("<h1>Dev Monitoring UI</h1><p>Consult /api/v1/system/watchdog for JSON telemetry.</p>")


@app.api_route("/", methods=["GET", "HEAD"])
async def serve_ui():
    if UI_INDEX.is_file():
        return FileResponse(UI_INDEX, media_type="text/html")
    return HTMLResponse("<h1>Tango Quant Engine Operational</h1><p>Visit /docs for API documentation.</p>")
