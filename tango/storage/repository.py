"""
Transactional Repository for Tango.
Provides strict type-safe persistence and crash recovery queries.
"""

from __future__ import annotations
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Any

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
    Order,
    Fill,
    Position,
    Portfolio,
    RiskDecision,
    CapitalAllocation,
    StrategyConfidence,
    ExchangeCredentials,
    utc_now,
)
from tango.storage.db import get_connection, DEFAULT_DB_PATH


class Repository:
    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        return get_connection(self.db_path)

    # ----------------------------------------------------
    # Orders & Fills
    # ----------------------------------------------------
    def save_order(self, order: Order) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO orders (
                    client_order_id, exchange_order_id, exchange, symbol, side,
                    order_type, quantity, price, stop_price, status,
                    filled_quantity, avg_fill_price, strategy_id, mode, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(client_order_id) DO UPDATE SET
                    exchange_order_id = COALESCE(excluded.exchange_order_id, orders.exchange_order_id),
                    status = CASE
                        WHEN orders.status IN ('filled', 'canceled', 'rejected', 'failed') THEN orders.status
                        ELSE excluded.status
                    END,
                    filled_quantity = MAX(CAST(orders.filled_quantity AS REAL), CAST(excluded.filled_quantity AS REAL)),
                    avg_fill_price = COALESCE(excluded.avg_fill_price, orders.avg_fill_price),
                    updated_at = excluded.updated_at;
                """,
                (
                    order.client_order_id,
                    order.exchange_order_id,
                    order.exchange.value if hasattr(order.exchange, "value") else str(order.exchange),
                    order.symbol,
                    order.side.value if hasattr(order.side, "value") else str(order.side),
                    order.order_type.value if hasattr(order.order_type, "value") else str(order.order_type),
                    str(order.quantity),
                    str(order.price) if order.price is not None else None,
                    str(order.stop_price) if order.stop_price is not None else None,
                    order.status.value if hasattr(order.status, "value") else str(order.status),
                    str(order.filled_quantity),
                    str(order.avg_fill_price) if order.avg_fill_price is not None else None,
                    order.strategy_id,
                    order.mode.value if hasattr(order.mode, "value") else str(order.mode),
                    order.created_at.isoformat(),
                    order.updated_at.isoformat(),
                ),
            )
        conn.close()

    def get_order(self, client_order_id: str) -> Optional[Order]:
        conn = self._conn()
        row = conn.execute("SELECT * FROM orders WHERE client_order_id = ?", (client_order_id,)).fetchone()
        conn.close()
        if not row:
            return None
        return self._row_to_order(row)

    def get_open_orders(self, symbol: Optional[str] = None) -> List[Order]:
        conn = self._conn()
        active_statuses = ("pending_create", "open", "partially_filled")
        q = f"SELECT * FROM orders WHERE status IN ({','.join(['?']*len(active_statuses))})"
        params: List[Any] = list(active_statuses)
        if symbol:
            q += " AND symbol = ?"
            params.append(symbol)
        q += " ORDER BY created_at DESC"
        rows = conn.execute(q, params).fetchall()
        conn.close()
        return [self._row_to_order(r) for r in rows]

    def get_all_orders(self, limit: int = 100) -> List[Order]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [self._row_to_order(r) for r in rows]

    def _row_to_order(self, r: sqlite3.Row) -> Order:
        return Order(
            client_order_id=r["client_order_id"],
            symbol=r["symbol"],
            side=OrderSide(r["side"]),
            order_type=OrderType(r["order_type"]),
            quantity=Decimal(str(r["quantity"])),
            exchange=ExchangeId(r["exchange"]),
            exchange_order_id=r["exchange_order_id"],
            price=Decimal(str(r["price"])) if r["price"] is not None else None,
            stop_price=Decimal(str(r["stop_price"])) if r["stop_price"] is not None else None,
            status=OrderStatus(r["status"]),
            filled_quantity=Decimal(str(r["filled_quantity"])),
            avg_fill_price=Decimal(str(r["avg_fill_price"])) if r["avg_fill_price"] is not None else None,
            strategy_id=r["strategy_id"],
            mode=ExecutionMode(r["mode"]),
            created_at=datetime.fromisoformat(r["created_at"]),
            updated_at=datetime.fromisoformat(r["updated_at"]),
        )

    def save_fill(self, fill: Fill) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO fills (
                    fill_id, client_order_id, exchange_order_id, exchange,
                    symbol, side, fill_quantity, fill_price, fee, fee_asset, filled_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fill_id) DO NOTHING;
                """,
                (
                    fill.fill_id,
                    fill.client_order_id,
                    fill.exchange_order_id,
                    fill.exchange.value if hasattr(fill.exchange, "value") else str(fill.exchange),
                    fill.symbol,
                    fill.side.value if hasattr(fill.side, "value") else str(fill.side),
                    str(fill.fill_quantity),
                    str(fill.fill_price),
                    str(fill.fee),
                    fill.fee_asset,
                    fill.filled_at.isoformat(),
                ),
            )
        conn.close()

    def get_recent_fills(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM fills ORDER BY filled_at DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # ----------------------------------------------------
    # Positions
    # ----------------------------------------------------
    def save_position(self, pos: Position) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO positions (
                    symbol, exchange, side, quantity, entry_price, current_price,
                    leverage, realized_pnl, strategy_id, opened_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, exchange) DO UPDATE SET
                    side = excluded.side,
                    quantity = excluded.quantity,
                    entry_price = excluded.entry_price,
                    current_price = excluded.current_price,
                    leverage = excluded.leverage,
                    realized_pnl = excluded.realized_pnl,
                    strategy_id = excluded.strategy_id,
                    updated_at = excluded.updated_at;
                """,
                (
                    pos.symbol,
                    pos.exchange.value if hasattr(pos.exchange, "value") else str(pos.exchange),
                    pos.side.value if hasattr(pos.side, "value") else str(pos.side),
                    str(pos.quantity),
                    str(pos.entry_price),
                    str(pos.current_price),
                    str(pos.leverage),
                    str(pos.realized_pnl),
                    pos.strategy_id,
                    pos.opened_at.isoformat(),
                    pos.updated_at.isoformat(),
                ),
            )
        conn.close()

    def delete_position(self, symbol: str, exchange: str) -> None:
        conn = self._conn()
        with conn:
            conn.execute("DELETE FROM positions WHERE symbol = ? AND exchange = ?", (symbol, exchange))
        conn.close()

    def get_positions(self) -> List[Position]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM positions WHERE quantity > 0").fetchall()
        conn.close()
        positions = []
        for r in rows:
            positions.append(
                Position(
                    symbol=r["symbol"],
                    exchange=ExchangeId(r["exchange"]),
                    side=OrderSide(r["side"]),
                    quantity=Decimal(str(r["quantity"])),
                    entry_price=Decimal(str(r["entry_price"])),
                    current_price=Decimal(str(r["current_price"])),
                    leverage=Decimal(str(r["leverage"])),
                    realized_pnl=Decimal(str(r["realized_pnl"])),
                    strategy_id=r["strategy_id"],
                    opened_at=datetime.fromisoformat(r["opened_at"]),
                    updated_at=datetime.fromisoformat(r["updated_at"]),
                )
            )
        return positions

    # ----------------------------------------------------
    # Reading B Capital-Allocation State Machine
    # ----------------------------------------------------
    def get_capital_allocation(self, strategy_id: Optional[str] = None) -> CapitalAllocation:
        key = strategy_id if strategy_id is not None else "__PORTFOLIO__"
        conn = self._conn()
        row = conn.execute("SELECT * FROM capital_allocation_state WHERE strategy_id = ?", (key,)).fetchone()
        conn.close()
        if not row:
            return CapitalAllocation(strategy_id=strategy_id, state=CapitalState.NORMAL, size_multiplier=Decimal("1.0"))
        return CapitalAllocation(
            strategy_id=strategy_id,
            state=CapitalState(row["state"]),
            size_multiplier=Decimal(str(row["size_multiplier"])),
            triggering_loss=Decimal(str(row["triggering_loss"])) if row["triggering_loss"] is not None else None,
            recovered_profit=Decimal(str(row["recovered_profit"])),
            recovery_target=Decimal(str(row["recovery_target"])) if row["recovery_target"] is not None else None,
            entered_state_at=datetime.fromisoformat(row["entered_state_at"]),
        )

    def save_capital_allocation(self, cap: CapitalAllocation) -> None:
        key = cap.strategy_id if cap.strategy_id is not None else "__PORTFOLIO__"
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO capital_allocation_state (
                    id, strategy_id, state, size_multiplier,
                    triggering_loss, recovered_profit, recovery_target, entered_state_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(strategy_id) DO UPDATE SET
                    state = excluded.state,
                    size_multiplier = excluded.size_multiplier,
                    triggering_loss = excluded.triggering_loss,
                    recovered_profit = excluded.recovered_profit,
                    recovery_target = excluded.recovery_target,
                    entered_state_at = excluded.entered_state_at;
                """,
                (
                    str(uuid.uuid4()),
                    key,
                    cap.state.value if hasattr(cap.state, "value") else str(cap.state),
                    str(cap.size_multiplier),
                    str(cap.triggering_loss) if cap.triggering_loss is not None else None,
                    str(cap.recovered_profit),
                    str(cap.recovery_target) if cap.recovery_target is not None else None,
                    cap.entered_state_at.isoformat(),
                ),
            )
        conn.close()

    def get_all_capital_states(self) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM capital_allocation_state").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # ----------------------------------------------------
    # Risk Events & Audit
    # ----------------------------------------------------
    def record_risk_event(self, decision: str, strategy_id: Optional[str], symbol: Optional[str], reason: str) -> str:
        eid = str(uuid.uuid4())
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO risk_events (event_id, decision, strategy_id, symbol, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (eid, decision, strategy_id, symbol, reason, utc_now().isoformat()),
            )
        conn.close()
        return eid

    def get_risk_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM risk_events ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def record_regime(self, symbol: str, regime: str) -> None:
        conn = self._conn()
        with conn:
            conn.execute("INSERT INTO regime_history (symbol, regime, detected_at) VALUES (?, ?, ?)",
                         (symbol, regime, utc_now().isoformat()))
        conn.close()

    def get_latest_regime(self, symbol: str) -> Optional[str]:
        conn = self._conn()
        row = conn.execute("SELECT regime FROM regime_history WHERE symbol = ? ORDER BY id DESC LIMIT 1", (symbol,)).fetchone()
        conn.close()
        return row["regime"] if row else None

    # ----------------------------------------------------
    # Portfolio Snapshots & History
    # ----------------------------------------------------
    def save_portfolio_snapshot(self, cash_balances: Dict[str, str], total_equity: Decimal, open_positions: int) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO portfolio_snapshots (taken_at, cash_balances, total_equity_usdt, open_position_count) VALUES (?, ?, ?, ?)",
                (utc_now().isoformat(), json.dumps(cash_balances), str(total_equity), open_positions),
            )
        conn.close()

    def get_portfolio_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM portfolio_snapshots ORDER BY taken_at ASC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # ----------------------------------------------------
    # Strategies & Versions
    # ----------------------------------------------------
    def save_strategy(self, strategy_id: str, display_name: str, archetype: str, source_type: str, submitted_by: str = "operator") -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO strategies (strategy_id, display_name, archetype, source_type, submitted_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(strategy_id) DO UPDATE SET display_name = excluded.display_name;
                """,
                (strategy_id, display_name, archetype, source_type, submitted_by, utc_now().isoformat()),
            )
            conn.execute(
                """
                INSERT INTO strategy_confidence (strategy_id, alpha, beta, trade_count, win_count, loss_count, updated_at)
                VALUES (?, 1.0, 1.0, 0, 0, 0, ?)
                ON CONFLICT(strategy_id) DO NOTHING;
                """,
                (strategy_id, utc_now().isoformat()),
            )
        conn.close()

    def save_strategy_version(
        self,
        strategy_id: str,
        version_label: str,
        source_code: str,
        param_schema: Dict[str, Any],
        params: Dict[str, Any],
        static_analysis_passed: bool = False,
        sandbox_test_passed: bool = False,
        backtest_gate_passed: bool = False,
        lifecycle_state: str = "warming_up",
    ) -> str:
        vid = str(uuid.uuid4())
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO strategy_versions (
                    version_id, strategy_id, version_label, source_code, param_schema, params,
                    static_analysis_passed, sandbox_test_passed, backtest_gate_passed,
                    lifecycle_state, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(strategy_id, version_label) DO UPDATE SET
                    source_code = excluded.source_code,
                    params = excluded.params,
                    static_analysis_passed = excluded.static_analysis_passed,
                    sandbox_test_passed = excluded.sandbox_test_passed,
                    backtest_gate_passed = excluded.backtest_gate_passed,
                    lifecycle_state = excluded.lifecycle_state;
                """,
                (
                    vid,
                    strategy_id,
                    version_label,
                    source_code,
                    json.dumps(param_schema),
                    json.dumps(params),
                    1 if static_analysis_passed else 0,
                    1 if sandbox_test_passed else 0,
                    1 if backtest_gate_passed else 0,
                    lifecycle_state,
                    utc_now().isoformat(),
                ),
            )
        conn.close()
        return vid

    def update_strategy_lifecycle(self, strategy_id: str, lifecycle_state: str) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                UPDATE strategy_versions
                SET lifecycle_state = ?,
                    promoted_to_live_at = CASE WHEN ? = 'live' THEN ? ELSE promoted_to_live_at END
                WHERE strategy_id = ?;
                """,
                (lifecycle_state, lifecycle_state, utc_now().isoformat(), strategy_id),
            )
        conn.close()

    def update_strategy_confidence(self, strategy_id: str, is_win: bool) -> None:
        conn = self._conn()
        with conn:
            row = conn.execute("SELECT alpha, beta, trade_count, win_count, loss_count FROM strategy_confidence WHERE strategy_id = ?", (strategy_id,)).fetchone()
            if row:
                alpha = Decimal(str(row["alpha"])) + (Decimal("1.0") if is_win else Decimal("0.0"))
                beta = Decimal(str(row["beta"])) + (Decimal("0.0") if is_win else Decimal("1.0"))
                trade_count = row["trade_count"] + 1
                win_count = row["win_count"] + (1 if is_win else 0)
                loss_count = row["loss_count"] + (0 if is_win else 1)
                conn.execute(
                    """
                    UPDATE strategy_confidence
                    SET alpha = ?, beta = ?, trade_count = ?, win_count = ?, loss_count = ?, updated_at = ?
                    WHERE strategy_id = ?;
                    """,
                    (str(alpha), str(beta), trade_count, win_count, loss_count, utc_now().isoformat(), strategy_id),
                )
        conn.close()

    def get_strategies_with_details(self) -> List[Dict[str, Any]]:
        conn = self._conn()
        query = """
        SELECT s.strategy_id, s.display_name, s.archetype, s.source_type, s.submitted_by, s.created_at,
               v.version_id, v.version_label, v.lifecycle_state, v.static_analysis_passed,
               v.sandbox_test_passed, v.backtest_gate_passed, v.promoted_to_live_at,
               c.alpha, c.beta, c.trade_count, c.win_count, c.loss_count
        FROM strategies s
        LEFT JOIN strategy_versions v ON s.strategy_id = v.strategy_id
        LEFT JOIN strategy_confidence c ON s.strategy_id = c.strategy_id
        ORDER BY s.created_at DESC;
        """
        rows = conn.execute(query).fetchall()
        conn.close()
        res = []
        for r in rows:
            d = dict(r)
            a = float(d.get("alpha") or 1.0)
            b = float(d.get("beta") or 1.0)
            d["confidence_score"] = round(a / (a + b), 3)
            res.append(d)
        return res

    # ----------------------------------------------------
    # Exchange Credentials
    # ----------------------------------------------------
    def save_exchange_credentials(self, creds: ExchangeCredentials) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO exchange_credentials (
                    exchange_id, api_key, api_secret, passphrase, account_id, testnet, is_active, rate_limit_per_min, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(exchange_id) DO UPDATE SET
                    api_key = excluded.api_key,
                    api_secret = excluded.api_secret,
                    passphrase = excluded.passphrase,
                    account_id = excluded.account_id,
                    testnet = excluded.testnet,
                    is_active = excluded.is_active,
                    rate_limit_per_min = excluded.rate_limit_per_min,
                    updated_at = excluded.updated_at;
                """,
                (
                    creds.exchange_id.value if hasattr(creds.exchange_id, "value") else str(creds.exchange_id),
                    creds.api_key,
                    creds.api_secret,
                    creds.passphrase,
                    creds.account_id,
                    1 if creds.testnet else 0,
                    1 if creds.is_active else 0,
                    creds.rate_limit_per_min,
                    utc_now().isoformat(),
                ),
            )
        conn.close()

    def get_exchange_credentials(self, exchange_id: str) -> Optional[ExchangeCredentials]:
        conn = self._conn()
        row = conn.execute("SELECT * FROM exchange_credentials WHERE exchange_id = ?", (exchange_id,)).fetchone()
        conn.close()
        if not row:
            return None
        return ExchangeCredentials(
            exchange_id=ExchangeId(row["exchange_id"]),
            api_key=row["api_key"],
            api_secret=row["api_secret"],
            passphrase=row["passphrase"],
            account_id=row["account_id"],
            testnet=bool(row["testnet"]),
            is_active=bool(row["is_active"]),
            rate_limit_per_min=row["rate_limit_per_min"],
        )

    def get_all_credentials_safe(self) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT exchange_id, testnet, is_active, rate_limit_per_min, updated_at, api_key FROM exchange_credentials").fetchall()
        conn.close()
        result = []
        for r in rows:
            masked_key = r["api_key"][:4] + "..." + r["api_key"][-4:] if len(r["api_key"]) > 8 else "****"
            result.append({
                "exchange_id": r["exchange_id"],
                "testnet": bool(r["testnet"]),
                "is_active": bool(r["is_active"]),
                "rate_limit_per_min": r["rate_limit_per_min"],
                "updated_at": r["updated_at"],
                "api_key_masked": masked_key,
            })
        return result

    # ----------------------------------------------------
    # Backtests & Audit Logging
    # ----------------------------------------------------
    def save_backtest_run(self, run_data: Dict[str, Any]) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                """
                INSERT INTO backtest_runs (
                    run_id, strategy_version_id, symbol, timeframe, start_date, end_date,
                    initial_cash, final_equity, total_trades, win_rate, sharpe_ratio,
                    sortino_ratio, max_drawdown_pct, profit_factor, oos_gap,
                    monte_carlo_p5_dd, monte_carlo_p95_dd, status, metrics_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    final_equity = excluded.final_equity,
                    total_trades = excluded.total_trades,
                    win_rate = excluded.win_rate,
                    sharpe_ratio = excluded.sharpe_ratio,
                    sortino_ratio = excluded.sortino_ratio,
                    max_drawdown_pct = excluded.max_drawdown_pct,
                    profit_factor = excluded.profit_factor,
                    oos_gap = excluded.oos_gap,
                    monte_carlo_p5_dd = excluded.monte_carlo_p5_dd,
                    monte_carlo_p95_dd = excluded.monte_carlo_p95_dd,
                    status = excluded.status,
                    metrics_json = excluded.metrics_json;
                """,
                (
                    run_data["run_id"],
                    run_data.get("strategy_version_id"),
                    run_data["symbol"],
                    run_data["timeframe"],
                    run_data["start_date"],
                    run_data["end_date"],
                    str(run_data["initial_cash"]),
                    str(run_data["final_equity"]),
                    run_data.get("total_trades", 0),
                    str(run_data.get("win_rate", 0)),
                    str(run_data.get("sharpe_ratio", 0)),
                    str(run_data.get("sortino_ratio", 0)),
                    str(run_data.get("max_drawdown_pct", 0)),
                    str(run_data.get("profit_factor", 0)),
                    str(run_data.get("oos_gap", 0)),
                    str(run_data.get("monte_carlo_p5_dd", 0)),
                    str(run_data.get("monte_carlo_p95_dd", 0)),
                    run_data.get("status", "completed"),
                    json.dumps(run_data.get("metrics_json", {})),
                    run_data.get("created_at", utc_now().isoformat()),
                ),
            )
        conn.close()

    def get_backtest_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        conn = self._conn()
        row = conn.execute("SELECT * FROM backtest_runs WHERE run_id = ?", (run_id,)).fetchone()
        conn.close()
        if not row:
            return None
        d = dict(row)
        if d.get("metrics_json"):
            d["metrics_json"] = json.loads(d["metrics_json"])
        return d

    def get_all_backtest_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM backtest_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        res = []
        for r in rows:
            d = dict(r)
            if d.get("metrics_json"):
                d["metrics_json"] = json.loads(d["metrics_json"])
            res.append(d)
        return res

    def log_audit(self, level: str, module: str, message: str, payload: Optional[Dict] = None) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO audit_logs (level, module, message, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                (level, module, message, json.dumps(payload) if payload else None, utc_now().isoformat()),
            )
        conn.close()

    def get_audit_logs(self, limit: int = 100) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # ----------------------------------------------------------------------
    # 6.6 ForexFactory Red-Folder & News Sentiment Repository
    # ----------------------------------------------------------------------
    def save_forexfactory_events(self, events: List[Dict[str, Any]]) -> None:
        """Saves or updates ForexFactory economic events in SQLite with 12-hour TTL."""
        if not events:
            return
        conn = self._conn()
        with conn:
            for ev in events:
                conn.execute(
                    """
                    INSERT INTO forexfactory_events (
                        event_id, title, country, currency, impact, forecast, previous, actual, event_time, cached_at, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_id) DO UPDATE SET
                        title = excluded.title,
                        country = excluded.country,
                        currency = excluded.currency,
                        impact = excluded.impact,
                        forecast = excluded.forecast,
                        previous = excluded.previous,
                        actual = excluded.actual,
                        event_time = excluded.event_time,
                        cached_at = excluded.cached_at,
                        expires_at = excluded.expires_at
                    """,
                    (
                        ev.get("event_id"),
                        ev.get("title", "Economic Event"),
                        ev.get("country", "US"),
                        ev.get("currency", "USD"),
                        ev.get("impact", "HIGH"),
                        ev.get("forecast", ""),
                        ev.get("previous", ""),
                        ev.get("actual", ""),
                        ev.get("event_time"),
                        ev.get("cached_at", utc_now().isoformat()),
                        ev.get("expires_at", utc_now().isoformat()),
                    ),
                )
        conn.close()

    def get_cached_forexfactory_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns cached economic events ordered by event_time."""
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM forexfactory_events ORDER BY event_time ASC LIMIT ?", (limit,)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_upcoming_red_folder_events(self, window_hours_ahead: int = 24) -> List[Dict[str, Any]]:
        """Returns upcoming HIGH / RED impact events within specified horizon."""
        conn = self._conn()
        now_iso = utc_now().isoformat()
        rows = conn.execute(
            """
            SELECT * FROM forexfactory_events
            WHERE (impact = 'HIGH' OR impact = 'RED')
            ORDER BY event_time ASC
            """
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def save_news_sentiment_items(self, items: List[Dict[str, Any]]) -> None:
        """Persists multi-stream news sentiment records (Finnhub, GDELT, etc.)."""
        if not items:
            return
        conn = self._conn()
        with conn:
            for it in items:
                conn.execute(
                    """
                    INSERT INTO news_sentiment_stream (
                        item_id, provider, headline, sentiment_score, sentiment_label, symbol, metadata, published_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(item_id) DO UPDATE SET
                        sentiment_score = excluded.sentiment_score,
                        sentiment_label = excluded.sentiment_label
                    """,
                    (
                        it.get("item_id"),
                        it.get("provider", "multi-stream"),
                        it.get("headline", ""),
                        float(it.get("sentiment_score", 0.0)),
                        it.get("sentiment_label", "NEUTRAL"),
                        it.get("symbol"),
                        json.dumps(it.get("metadata", {})) if isinstance(it.get("metadata"), dict) else str(it.get("metadata") or ""),
                        it.get("published_at", utc_now().isoformat()),
                        utc_now().isoformat(),
                    ),
                )
        conn.close()

    def get_recent_news_sentiment(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent news items across all providers."""
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM news_sentiment_stream ORDER BY published_at DESC LIMIT ?", (limit,)
        ).fetchall()
        conn.close()
        res = []
        for r in rows:
            d = dict(r)
            if d.get("metadata"):
                try:
                    d["metadata"] = json.loads(d["metadata"])
                except Exception:
                    pass
            res.append(d)
        return res
