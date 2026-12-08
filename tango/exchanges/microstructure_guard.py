"""
Tango Microstructure & Exchange Edge-Case Guard.
Handles live exchange microstructure traps:
1. Dynamic exchange filter updates (tickSize, stepSize, minNotional).
2. Auto-Deleveraging (ADL) and liquidation cascade execution reports.
3. Maintenance mode and Reduce-Only / Post-Only market states.
4. Multi-asset portfolio margin with collateral haircuts & MMR tracking.
5. Server timestamp skew, EWMA clock offset, and dynamic recvWindow (-1021).
"""

from __future__ import annotations
import math
import time
import logging
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from enum import Enum
from typing import Dict, Optional, Tuple, Any, List

logger = logging.getLogger("tango.microstructure")


class MarketTradingMode(str, Enum):
    NORMAL = "NORMAL"
    CLOSE_ONLY = "CLOSE_ONLY"
    POST_ONLY_RESTRICTED = "POST_ONLY_RESTRICTED"
    MAINTENANCE = "MAINTENANCE"
    HALTED = "HALTED"


@dataclass
class ExchangeSymbolFilter:
    """Holds dynamic symbol trading rules refreshed from exchangeInfo."""
    symbol: str
    tick_size: Decimal = Decimal("0.01")
    step_size: Decimal = Decimal("0.001")
    min_notional: Decimal = Decimal("5.00")
    min_qty: Decimal = Decimal("0.001")
    max_qty: Decimal = Decimal("10000.0")
    min_price: Decimal = Decimal("0.01")
    max_price: Decimal = Decimal("1000000.0")
    last_updated_ts: float = field(default_factory=time.time)

    def quantize_price(self, price: Decimal | float) -> Decimal:
        p = Decimal(str(price)) if not isinstance(price, Decimal) else price
        if self.tick_size <= Decimal("0"):
            return p
        steps = (p / self.tick_size).to_integral_value(rounding=ROUND_HALF_UP)
        return steps * self.tick_size

    def quantize_qty(self, qty: Decimal | float) -> Decimal:
        q = Decimal(str(qty)) if not isinstance(qty, Decimal) else qty
        if self.step_size <= Decimal("0"):
            return q
        steps = (q / self.step_size).to_integral_value(rounding=ROUND_FLOOR)
        return steps * self.step_size

    def validate_order(self, price: Decimal | float, qty: Decimal | float) -> Tuple[bool, str]:
        p = self.quantize_price(price)
        q = self.quantize_qty(qty)

        if p < self.min_price:
            return False, f"Price {p} below minPrice {self.min_price}"
        if p > self.max_price:
            return False, f"Price {p} above maxPrice {self.max_price}"
        if q < self.min_qty:
            return False, f"Quantity {q} below minQty {self.min_qty}"
        if q > self.max_qty:
            return False, f"Quantity {q} above maxQty {self.max_qty}"

        notional = p * q
        if notional < self.min_notional:
            return False, f"Notional {notional:.2f} below minNotional {self.min_notional:.2f}"

        return True, "VALID"


class ExchangeClockSync:
    """
    Rolling EWMA server time offset estimator.
    Eliminates -1021 'Timestamp outside of recvWindow' rejections without blocking NTP calls.
    """
    def __init__(self, default_recv_window_ms: int = 5000, max_recv_window_ms: int = 10000):
        self.time_offset_ms: float = 0.0
        self.ewma_alpha: float = 0.2
        self.default_recv_window_ms = default_recv_window_ms
        self.max_recv_window_ms = max_recv_window_ms
        self.current_recv_window_ms = default_recv_window_ms
        self.last_sync_ts = 0.0
        self.skew_samples = 0

    def update_server_time(self, server_time_ms: int, round_trip_ms: float = 20.0) -> None:
        """
        Calculates time offset Delta = T_server - T_client - RTT/2.
        Updates running EWMA to smooth network jitter.
        """
        client_now_ms = time.time() * 1000.0
        estimated_server_now = float(server_time_ms) + (round_trip_ms / 2.0)
        instant_offset = estimated_server_now - client_now_ms

        if self.skew_samples == 0:
            self.time_offset_ms = instant_offset
        else:
            self.time_offset_ms = (self.ewma_alpha * instant_offset) + ((1.0 - self.ewma_alpha) * self.time_offset_ms)

        self.skew_samples += 1
        self.last_sync_ts = time.time()

        # Dynamic recvWindow: if latency or skew is elevated, widen window up to max
        if round_trip_ms > 100.0 or abs(self.time_offset_ms) > 1000.0:
            self.current_recv_window_ms = min(self.max_recv_window_ms, int(self.default_recv_window_ms * 1.5))
        else:
            self.current_recv_window_ms = self.default_recv_window_ms

    def get_synced_timestamp_ms(self) -> int:
        """Returns client timestamp adjusted for exchange server drift."""
        return int((time.time() * 1000.0) + self.time_offset_ms)

    def handle_1021_error(self, server_header_date_ms: Optional[int] = None) -> None:
        """High-priority single-shot recalibration on -1021 rejection."""
        if server_header_date_ms:
            self.update_server_time(server_header_date_ms, round_trip_ms=50.0)
        self.current_recv_window_ms = min(self.max_recv_window_ms, self.current_recv_window_ms + 2000)
        logger.warning(
            f"[CLOCK SYNC] Recalibrated clock offset to {self.time_offset_ms:.1f}ms, "
            f"widened recvWindow to {self.current_recv_window_ms}ms"
        )


class MaintenanceModeDetector:
    """
    Monitors exchange error responses and WebSocket status frames to instantly
    trip safety circuits when an exchange enters degraded or reduce-only state.
    """
    MAINTENANCE_CODES = {-1001, 10002}
    REDUCE_ONLY_CODES = {-4131, -2010, 110007}
    POST_ONLY_CODES = {110043, -5022}
    RATE_LIMIT_CODES = {-1003, 10006, 429}

    def __init__(self):
        self._modes: Dict[str, MarketTradingMode] = {}

    def get_mode(self, symbol: str) -> MarketTradingMode:
        return self._modes.get(symbol, MarketTradingMode.NORMAL)

    def set_mode(self, symbol: str, mode: MarketTradingMode) -> None:
        old = self._modes.get(symbol, MarketTradingMode.NORMAL)
        if old != mode:
            logger.warning(f"[MARKET STATE] {symbol} transitioned from {old.value} to {mode.value}")
            self._modes[symbol] = mode

    def evaluate_error_code(self, symbol: str, error_code: int, error_msg: str = "") -> MarketTradingMode:
        msg = error_msg.lower()
        if error_code in self.MAINTENANCE_CODES or "maintenance" in msg:
            self.set_mode(symbol, MarketTradingMode.MAINTENANCE)
            return MarketTradingMode.MAINTENANCE
        elif error_code in self.REDUCE_ONLY_CODES or "reduceonly" in msg or "reduce-only" in msg or "close only" in msg:
            self.set_mode(symbol, MarketTradingMode.CLOSE_ONLY)
            return MarketTradingMode.CLOSE_ONLY
        elif error_code in self.POST_ONLY_CODES or "post-only" in msg:
            self.set_mode(symbol, MarketTradingMode.POST_ONLY_RESTRICTED)
            return MarketTradingMode.POST_ONLY_RESTRICTED
        return self.get_mode(symbol)


@dataclass
class MultiAssetPortfolioMarginGuard:
    """
    Calculates haircut-adjusted equity and Maintenance Margin Ratio (MMR)
    across multi-asset collateral portfolios (Binance Portfolio Margin / Bybit UTA).
    """
    # Asset collateral haircuts: Haircut = 1.0 - CollateralRate
    haircuts: Dict[str, Decimal] = field(default_factory=lambda: {
        "USDT": Decimal("0.00"),  # 100% collateral value
        "USDC": Decimal("0.00"),  # 100% collateral value
        "BTC":  Decimal("0.05"),  # 95% collateral value
        "ETH":  Decimal("0.10"),  # 90% collateral value
        "SOL":  Decimal("0.15"),  # 85% collateral value
        "BNB":  Decimal("0.15"),  # 85% collateral value
    })

    warning_mmr_threshold: Decimal = Decimal("0.70")  # 70% MMR warning
    critical_mmr_threshold: Decimal = Decimal("0.80") # 80% MMR: Halt new risk orders

    def compute_effective_equity(
        self,
        balances: Dict[str, Decimal],
        prices: Dict[str, Decimal],
    ) -> Decimal:
        """
        Total Effective Equity = sum(Balance_i * Price_i * (1 - Haircut_i))
        """
        total_effective = Decimal("0.0")
        for asset, qty in balances.items():
            if qty <= Decimal("0"):
                continue
            price = prices.get(f"{asset}USDT", prices.get(asset, Decimal("1.0") if asset in ("USDT", "USDC") else Decimal("0.0")))
            haircut = self.haircuts.get(asset, Decimal("0.30")) # 30% default haircut for untracked altcoins
            collateral_factor = max(Decimal("0.0"), Decimal("1.0") - haircut)
            asset_val = qty * price * collateral_factor
            total_effective += asset_val

        return total_effective

    def evaluate_margin_ratio(
        self,
        maintenance_margin_required: Decimal,
        effective_equity: Decimal,
    ) -> Tuple[Decimal, str]:
        """
        Calculates MMR = Maintenance Margin Required / Effective Equity.
        Returns (mmr, status_directive).
        """
        if effective_equity <= Decimal("0.0"):
            return Decimal("1.0"), "INSOLVENT_HALT"

        mmr = maintenance_margin_required / effective_equity

        if mmr >= self.critical_mmr_threshold:
            return mmr, "CRITICAL_HALT_NEW_RISK"
        elif mmr >= self.warning_mmr_threshold:
            return mmr, "WARNING_DE_RISK"
        return mmr, "HEALTHY"


class ADLLiquidationHandler:
    """
    Handles unprompted exchange-initiated ADL (Auto-Deleveraging) and
    Liquidation execution reports without crashing the position state machine.
    """
    def __init__(self):
        self.adl_events_handled: int = 0
        self.liquidation_events_handled: int = 0

    def process_execution_report(
        self,
        report_data: Dict[str, Any],
        positions: Dict[str, Any],
        open_orders: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Ingests user data stream execution report:
        Binance: X == 'ADL' or o == 'LIQUIDATION'
        Bybit: execType == 'Bust' or execType == 'Adl'
        """
        exec_type = str(report_data.get("X") or report_data.get("execType") or "").upper()
        symbol = str(report_data.get("s") or report_data.get("symbol") or "")
        filled_qty = Decimal(str(report_data.get("l") or report_data.get("execQty") or "0.0"))
        fill_price = Decimal(str(report_data.get("L") or report_data.get("execPrice") or "0.0"))

        is_adl = "ADL" in exec_type
        is_liq = "LIQUIDATION" in exec_type or "BUST" in exec_type

        if not (is_adl or is_liq):
            return {"action": "STANDARD_EXECUTION", "symbol": symbol}

        action_type = "ADL" if is_adl else "LIQUIDATION"
        if is_adl:
            self.adl_events_handled += 1
        else:
            self.liquidation_events_handled += 1

        logger.critical(
            f"[UNPROMPTED {action_type} EVENT] Symbol: {symbol}, "
            f"Forced Reduction Qty: {filled_qty}, Fill Price: {fill_price}"
        )

        # Step 1: Update local position cleanly
        pos = positions.get(symbol)
        if pos:
            # Safely decrement position size without raising
            old_qty = Decimal(str(pos.quantity))
            new_qty = max(Decimal("0.0"), old_qty - filled_qty)
            pos.quantity = new_qty
            if new_qty == Decimal("0.0"):
                logger.info(f"[{action_type}] Local position on {symbol} flattened cleanly.")

        # Step 2: Cancel all dangling open orders on that symbol
        canceled_orders = []
        for oid, ord_obj in list(open_orders.items()):
            if getattr(ord_obj, "symbol", "") == symbol:
                canceled_orders.append(oid)
                del open_orders[oid]

        return {
            "action": f"FORCED_{action_type}_PROCESSED",
            "symbol": symbol,
            "forced_qty": str(filled_qty),
            "fill_price": str(fill_price),
            "canceled_dangling_orders": canceled_orders,
        }
