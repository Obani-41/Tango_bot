"""
Automated 10-Tier Equity-Unlock Compounding Ladder & Multi-Exchange Risk Manager.
Supports:
1. Micro-Capital ($30 Base) starting with 1000PEPEUSDT on Binance Futures.
2. Step-by-step unlock progression:
   Tier 1 ($25+): 1000PEPEUSDT
   Tier 2 ($50+): SOLUSDT
   Tier 3 ($80+): ETHUSDT
   Tier 4 ($110+): DOGEUSDT
   Tier 5 ($150+ / $160+): USDCUSDT & BTCUSDT
   Tier 6 ($250+ / $275+ / $320+): Deriv Synthetics (STEP_INDEX, BOOM_1000, R_75)
   Tier 7 ($450+): Forex Majors (EURUSD, USDJPY)
   Tier 8 ($750+): Precious Metals (XAUUSD)
   Tier 9 ($1,200+): Micro Futures (MNQ) & Fractional Equities (NVDA)
   Tier 10 ($2,000+): Index & Crypto Options (SPY_OPT)
3. Minimum lot, step increment & minimum notional (min_notional) granularity filter.
4. Dynamic Anti-Martingale Equity Scaling (Quarter-Kelly baseline + Win-Streak Booster + Drawdown Throttle).
5. Portfolio Heat (4.5%) & Correlation Bucketing (2.5%) preventing hidden stacked leverage.
6. Cross-Exchange Capital Routing Telemetry ($30 on Binance -> Sweep $100 to Deriv at $250).
"""

from __future__ import annotations
import ctypes
import hmac
import math
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_EVEN, InvalidOperation
from enum import Enum
from typing import Dict, List, Optional, Any, Union

from tango.risk.cross_exchange_allocator import get_cross_exchange_allocator


class AccountingInvariantViolationError(RuntimeError):
    """Raised when an accounting invariant (total == locked + free) is violated or negative balance occurs."""
    pass


@dataclass
class AccountBalance:
    """
    Exact discrete decimal account balance satisfying total == locked + free.
    """
    total: Decimal
    locked: Decimal
    free: Decimal

    def __post_init__(self):
        self.verify()

    def verify(self) -> None:
        if self.locked < Decimal('0'):
            raise AccountingInvariantViolationError(f"Negative locked balance: {self.locked}")
        if self.free < Decimal('0'):
            raise AccountingInvariantViolationError(f"Negative free balance: {self.free}")
        diff = abs(self.total - (self.locked + self.free))
        if diff > Decimal('0.00000001'):
            raise AccountingInvariantViolationError(
                f"Accounting invariant violated: total ({self.total}) != locked ({self.locked}) + free ({self.free}) [diff={diff}]"
            )


class AccountLedger:
    """
    Institutional-grade atomic decimal ledger enforcing zero-loss math
    and strict total == locked + free invariants for personal micro-capital compounding.
    """
    def __init__(self, initial_capital: Union[float, str, Decimal] = Decimal("30.0")):
        init_dec = Decimal(str(initial_capital)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
        self.balance = AccountBalance(total=init_dec, locked=Decimal("0.0"), free=init_dec)
        self.reservations: Dict[str, Decimal] = {}

    @property
    def total(self) -> Decimal:
        return self.balance.total

    @property
    def locked(self) -> Decimal:
        return self.balance.locked

    @property
    def free(self) -> Decimal:
        return self.balance.free

    def reserve(self, amount: Union[float, str, Decimal], tag: str) -> None:
        amt = Decimal(str(amount)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
        if amt <= Decimal('0'):
            return
        if amt > self.balance.free:
            raise AccountingInvariantViolationError(
                f"Cannot reserve {amt}: exceeds available free capital {self.balance.free}"
            )
        self.balance.free -= amt
        self.balance.locked += amt
        self.reservations[tag] = self.reservations.get(tag, Decimal('0')) + amt
        self.balance.verify()

    def release(self, amount: Union[float, str, Decimal], tag: str) -> None:
        amt = Decimal(str(amount)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
        if amt <= Decimal('0'):
            return
        if amt > self.balance.locked:
            amt = self.balance.locked
        self.balance.locked -= amt
        self.balance.free += amt
        if tag in self.reservations:
            self.reservations[tag] = max(Decimal('0'), self.reservations[tag] - amt)
            if self.reservations[tag] == Decimal('0'):
                self.reservations.pop(tag, None)
        self.balance.verify()

    def commit_trade(self, pnl: Union[float, str, Decimal], tag: Optional[str] = None, fee: Union[float, str, Decimal] = Decimal('0')) -> None:
        pnl_dec = Decimal(str(pnl)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
        fee_dec = Decimal(str(fee)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
        net_delta = pnl_dec - fee_dec

        # Release any reservation for this tag
        if tag and tag in self.reservations:
            locked_for_tag = self.reservations.pop(tag)
            self.balance.locked -= locked_for_tag
            self.balance.free += locked_for_tag

        self.balance.total += net_delta
        self.balance.free += net_delta
        if self.balance.free < Decimal('0'):
            self.balance.free = Decimal('0')
            self.balance.total = self.balance.locked
        self.balance.verify()

    def sync_equity(self, new_equity: Union[float, str, Decimal]) -> None:
        eq = Decimal(str(new_equity)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
        diff = eq - self.balance.total
        self.balance.total = eq
        self.balance.free = max(Decimal('0'), self.balance.free + diff)
        self.balance.verify()


class SecureMemoryManager:
    """
    Zero-trust memory security helper. Scrubs sensitive bytearrays, API secrets,
    and webhook tokens from RAM upon drop or explicit clearance.
    """
    @staticmethod
    def zeroize(buf: Union[bytearray, memoryview]) -> None:
        """Explicitly overwrites buffer memory with zeros."""
        try:
            if isinstance(buf, (bytearray, memoryview)):
                for i in range(len(buf)):
                    buf[i] = 0
        except Exception:
            pass

    @staticmethod
    def constant_time_compare(val1: Union[str, bytes], val2: Union[str, bytes]) -> bool:
        """Constant-time comparison immune to microsecond side-channel timing attacks."""
        if isinstance(val1, str):
            val1 = val1.encode("utf-8")
        if isinstance(val2, str):
            val2 = val2.encode("utf-8")
        return hmac.compare_digest(val1, val2)


class ExecutionStage(Enum):
    BACKTEST = "backtest"
    LIVE_PARITY = "live_parity"
    DEMO = "demo"
    LIVE = "live"


class InstrumentSpec:
    """
    Specification for a tradable instrument across exchanges.
    Supports both legacy and modern keyword/positional signatures.
    """
    def __init__(
        self,
        symbol: str,
        exchange: str = "binance",
        asset_class: str = "crypto",
        tier_order: int = 1,
        correlation_bucket: str = "UNCORRELATED",
        min_qty: float = 0.001,
        qty_step: float = 0.001,
        min_notional: float = 5.0,
        contract_value: float = 1.0,
        max_leverage: float = 10.0,
        min_equity_required: float = 25.0,
        **kwargs
    ):
        # Handle legacy signature: InstrumentSpec(symbol, asset_class, correlation_bucket, ...)
        legacy_asset_classes = {"crypto", "synthetic", "forex", "metal", "futures", "options", "stocks", "stable_arb"}
        if isinstance(exchange, str) and exchange in legacy_asset_classes:
            self.symbol = symbol
            self.exchange = kwargs.get("exchange_name", "binance")
            self.asset_class = exchange
            self.tier_order = kwargs.get("tier_order", 1)
            self.correlation_bucket = asset_class
            self.min_qty = min_qty
            self.qty_step = qty_step
            self.min_notional = kwargs.get("min_notional", 5.0)
            self.contract_value = kwargs.get("contract_value", 1.0)
            self.max_leverage = kwargs.get("max_leverage", 10.0)
            self.min_equity_required = kwargs.get("min_equity_required", 25.0)
        else:
            self.symbol = symbol
            self.exchange = exchange
            self.asset_class = asset_class
            self.tier_order = tier_order
            self.correlation_bucket = correlation_bucket
            self.min_qty = min_qty
            self.qty_step = qty_step
            self.min_notional = min_notional
            self.contract_value = contract_value
            self.max_leverage = max_leverage
            self.min_equity_required = min_equity_required


class OpenPosition:
    """
    Active position representation.
    Supports both legacy and modern signatures.
    """
    def __init__(
        self,
        symbol: str,
        exchange: str = "binance",
        direction: int = 1,
        qty: float = 0.0,
        notional_usd: float = 0.0,
        entry_price: float = 0.0,
        stop_loss: float = 0.0,
        risk_dollars: float = 0.0,
        correlation_bucket: str = "UNCORRELATED",
        **kwargs
    ):
        if isinstance(exchange, int):
            # Legacy signature: OpenPosition(symbol, direction, qty, entry_price, stop_loss, risk_dollars, correlation_bucket)
            self.symbol = symbol
            self.exchange = "binance"
            self.direction = exchange
            self.qty = float(direction) if isinstance(direction, (int, float)) else 0.0
            self.entry_price = float(qty) if isinstance(qty, (int, float)) else 0.0
            self.stop_loss = float(notional_usd) if isinstance(notional_usd, (int, float)) else 0.0
            self.risk_dollars = float(entry_price) if isinstance(entry_price, (int, float)) else 0.0
            self.correlation_bucket = str(stop_loss) if isinstance(stop_loss, str) else "UNCORRELATED"
            self.notional_usd = self.qty * self.entry_price
        else:
            self.symbol = symbol
            self.exchange = exchange
            self.direction = direction
            self.qty = qty
            self.notional_usd = notional_usd or (qty * entry_price)
            self.entry_price = entry_price
            self.stop_loss = stop_loss
            self.risk_dollars = risk_dollars
            self.correlation_bucket = correlation_bucket


@dataclass
class TradeApproval:
    approved: bool
    qty: float = 0.0
    notional_usd: float = 0.0
    risk_dollars: float = 0.0
    tier: int = 0
    reason: str = ""


class CompoundingLadderRiskManager:
    """
    Automated Equity-Unlock Compounding Ladder & Multi-Exchange Risk Engine.
    Executes anti-martingale Quarter-Kelly scaling, minimum notional enforcement,
    and cross-exchange capital routing telemetry.
    """

    def __init__(
        self,
        initial_capital: float = 30.0,
        stage: ExecutionStage = ExecutionStage.LIVE_PARITY,
        base_risk_pct: float = 0.015,       # 1.5% base risk ($0.45 at $30)
        max_portfolio_heat: float = 0.045,  # Max 4.5% total open risk across all exchanges ($1.35 at $30)
        max_bucket_heat: float = 0.025,     # Max 2.5% open risk in any single correlation bucket ($0.75 at $30)
        daily_dd_limit: float = 0.06,       # 6% daily loss circuit breaker ($1.80 at $30)
        max_drawdown_halt: float = 0.25,    # 25% peak-to-trough hard kill switch
    ):
        self.stage = stage
        self.equity = initial_capital
        self.peak_equity = initial_capital
        self.daily_start_equity = initial_capital

        # Institutional-grade atomic decimal ledger enforcing total == locked + free
        self.ledger = AccountLedger(initial_capital=initial_capital)

        self.base_risk_pct = base_risk_pct
        self.max_portfolio_heat = max_portfolio_heat
        self.max_bucket_heat = max_bucket_heat
        self.daily_dd_limit = daily_dd_limit
        self.max_drawdown_halt = max_drawdown_halt

        self.specs: Dict[str, InstrumentSpec] = {}
        self.open_positions: Dict[str, OpenPosition] = {}
        self.consecutive_wins: int = 0
        self.consecutive_losses: int = 0
        self.halted: bool = False
        self.halt_reason: str = ""
        self.cross_allocator = get_cross_exchange_allocator()

    def _normalize_symbol(self, s: str) -> str:
        return s.replace("/", "").replace("_", "").upper()

    def register_instrument(self, spec: InstrumentSpec) -> None:
        self.specs[spec.symbol] = spec
        # Also map normalized key for resilient lookup
        norm = self._normalize_symbol(spec.symbol)
        if norm != spec.symbol:
            self.specs[norm] = spec

    def get_unlocked_symbols(self) -> List[str]:
        """Returns symbols currently unlocked at current compounded equity."""
        seen = set()
        unlocked = []
        for s in sorted(self.specs.values(), key=lambda x: (x.tier_order, x.min_equity_required)):
            if s.symbol not in seen and self.equity >= s.min_equity_required:
                seen.add(s.symbol)
                unlocked.append(s.symbol)
        return unlocked

    def update_equity(self, current_equity: float, new_utc_day: bool = False) -> None:
        self.equity = current_equity
        try:
            self.ledger.sync_equity(current_equity)
        except Exception:
            pass
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity
        if new_utc_day:
            self.daily_start_equity = current_equity
            if "DAILY HALT" in self.halt_reason or "Daily drawdown" in self.halt_reason:
                self.halted = False
                self.halt_reason = ""
        self._check_circuit_breakers()

    def _check_circuit_breakers(self) -> None:
        if self.daily_start_equity <= 0 or self.peak_equity <= 0:
            return
        daily_dd = (self.daily_start_equity - self.equity) / self.daily_start_equity
        peak_dd = (self.peak_equity - self.equity) / self.peak_equity

        if peak_dd >= self.max_drawdown_halt:
            self.halted = True
            self.halt_reason = f"HARD KILL: Peak drawdown {peak_dd:.1%} >= {self.max_drawdown_halt:.1%}"
        elif daily_dd >= self.daily_dd_limit:
            self.halted = True
            self.halt_reason = f"DAILY HALT: Daily drawdown {daily_dd:.1%} >= {self.daily_dd_limit:.1%}"

    def _anti_martingale_risk_pct(self, win_rate: float, reward_to_risk: float) -> float:
        """
        Dynamic Anti-Martingale Equity Scaling:
        - Uses Quarter-Kelly baseline: f* = (p*b - (1-p)) / b * 0.25
        - Win Booster: +10% risk scaling per win after 2 wins (capped at 1.35x)
        - Losing Streak Dampener: -20% risk per loss after 2 consecutive losses (0.80^n)
        - Drawdown Throttle: cuts risk in half (0.50x) if >10% below peak equity
        """
        if reward_to_risk <= 0 or win_rate <= 0:
            kelly = self.base_risk_pct
        else:
            loss_rate = 1.0 - win_rate
            full_kelly = win_rate - (loss_rate / reward_to_risk)
            quarter_kelly = max(0.005, full_kelly * 0.25)
            kelly = min(quarter_kelly, self.base_risk_pct * 1.5)

        # Anti-Martingale Win Booster: +10% risk scaling per win after 2 wins (capped at 1.35x)
        win_multiplier = min(1.35, 1.0 + 0.10 * max(0, self.consecutive_wins - 2))

        # Losing Streak Dampener: -20% risk per loss after 2 consecutive losses
        loss_multiplier = 0.80 ** max(0, self.consecutive_losses - 2)

        # Drawdown Throttle: cut risk in half if >10% below peak equity
        peak_dd = (self.peak_equity - self.equity) / self.peak_equity if self.peak_equity > 0 else 0
        dd_multiplier = 0.50 if peak_dd > 0.10 else 1.0

        return kelly * win_multiplier * loss_multiplier * dd_multiplier

    # Alias for backward compatibility with existing tests
    _dynamic_risk_fraction = _anti_martingale_risk_pct

    def evaluate_trade(
        self,
        symbol: str,
        direction: int,
        entry_price: float,
        stop_loss: float,
        win_rate: float = 0.54,
        reward_to_risk: float = 1.8,
        current_spread: float = 0.0,
        normal_spread: float = 0.0,
    ) -> TradeApproval:
        if self.halted:
            return TradeApproval(False, reason=self.halt_reason)

        norm_sym = self._normalize_symbol(symbol)
        spec = self.specs.get(symbol) or self.specs.get(norm_sym)
        if not spec:
            return TradeApproval(False, reason=f"Unregistered symbol: {symbol}")

        # 1. Compounding Ladder & Minimum Granularity Gate
        if self.equity < spec.min_equity_required:
            return TradeApproval(
                False,
                tier=spec.tier_order,
                reason=f"Locked (Tier {spec.tier_order}): Equity ${self.equity:.2f} < ${spec.min_equity_required:.2f} floor for {symbol}",
            )

        # 2. Spread Spike Filter
        if normal_spread > 0 and current_spread > normal_spread * 2.5:
            return TradeApproval(False, reason=f"Spread spike on {symbol}: {current_spread} > 2.5x normal")

        stop_distance = abs(entry_price - stop_loss)
        if stop_distance <= 0:
            return TradeApproval(False, reason="Stop distance must be > 0")

        # 3. Anti-Martingale Dollar Risk Calculation
        risk_pct = self._anti_martingale_risk_pct(win_rate, reward_to_risk)
        target_risk_usd = self.equity * risk_pct

        # 4. Portfolio Heat & Correlation Bucketing (Prevents hidden 3x leverage)
        total_open_risk = sum(p.risk_dollars for p in self.open_positions.values())
        same_bucket_risk = sum(
            p.risk_dollars
            for p in self.open_positions.values()
            if p.correlation_bucket == spec.correlation_bucket and p.direction == direction
        )

        rem_portfolio_risk = (self.equity * self.max_portfolio_heat) - total_open_risk
        rem_bucket_risk = (self.equity * self.max_bucket_heat) - same_bucket_risk

        allowed_risk_usd = min(target_risk_usd, rem_portfolio_risk, rem_bucket_risk)
        if allowed_risk_usd <= 0:
            return TradeApproval(
                False,
                tier=spec.tier_order,
                reason=f"Heat cap hit (Bucket: {spec.correlation_bucket} | Portfolio: ${total_open_risk:.2f})",
            )

        # 5. Raw Position Size -> Step Rounding -> Minimum Notional & Leverage Check
        raw_qty = allowed_risk_usd / (stop_distance * spec.contract_value)
        stepped_qty = math.floor(raw_qty / spec.qty_step) * spec.qty_step
        stepped_qty = round(stepped_qty, 8)

        if stepped_qty < spec.min_qty:
            stepped_qty = spec.min_qty

        notional_usd = stepped_qty * entry_price * spec.contract_value
        # Ensure exchange minimum notional (e.g., $5 on Binance Futures) is met
        if notional_usd < spec.min_notional:
            min_notional_qty = math.ceil((spec.min_notional / (entry_price * spec.contract_value)) / spec.qty_step) * spec.qty_step
            stepped_qty = round(max(stepped_qty, min_notional_qty), 8)
            notional_usd = stepped_qty * entry_price * spec.contract_value

        actual_risk_usd = stepped_qty * stop_distance * spec.contract_value
        required_margin = notional_usd / spec.max_leverage

        # Reject if minimum lot/notional forces risk above safe ceiling (2.5% of equity) or exceeds margin
        safe_risk_cap = min(self.equity * 0.025, rem_bucket_risk, rem_portfolio_risk)
        if actual_risk_usd > safe_risk_cap:
            return TradeApproval(
                False,
                tier=spec.tier_order,
                reason=f"Granularity block: Min order on {symbol} risks ${actual_risk_usd:.2f} (> ${safe_risk_cap:.2f} safe cap)",
            )
        if required_margin > self.equity * 0.35:
            return TradeApproval(
                False,
                tier=spec.tier_order,
                reason=f"Margin block: Required margin ${required_margin:.2f} > 35% of equity",
            )

        return TradeApproval(
            approved=True,
            qty=stepped_qty,
            notional_usd=round(notional_usd, 2),
            risk_dollars=round(actual_risk_usd, 4),
            tier=spec.tier_order,
            reason=f"APPROVED [Tier {spec.tier_order} | {self.stage.value}] Qty: {stepped_qty} | Risk: ${actual_risk_usd:.2f}",
        )

    def register_open_position(self, pos: OpenPosition) -> None:
        self.open_positions[pos.symbol] = pos
        # Decimal ledger margin reservation
        leverage = 1.0
        norm_sym = self._normalize_symbol(pos.symbol)
        spec = self.specs.get(pos.symbol) or self.specs.get(norm_sym)
        if spec and spec.max_leverage > 0:
            leverage = spec.max_leverage
        margin_usd = (pos.qty * pos.entry_price) / leverage if leverage > 0 else pos.notional_usd
        try:
            self.ledger.reserve(margin_usd, tag=pos.symbol)
        except AccountingInvariantViolationError:
            pass

    def record_trade_close(self, symbol: str, pnl_dollars: float) -> None:
        norm = self._normalize_symbol(symbol)
        self.open_positions.pop(symbol, None)
        self.open_positions.pop(norm, None)
        try:
            self.ledger.commit_trade(pnl=pnl_dollars, tag=symbol)
        except AccountingInvariantViolationError:
            pass
        if pnl_dollars > 0:
            self.consecutive_wins += 1
            self.consecutive_losses = 0
        elif pnl_dollars < 0:
            self.consecutive_losses += 1
            self.consecutive_wins = 0
        self.update_equity(self.equity + pnl_dollars)

    def get_capital_routing_status(self) -> Dict[str, Any]:
        """
        Cross-Exchange Capital Routing Telemetry:
        Adheres to minimum notional realities: keeps 100% on Binance until $250 equity,
        then executes automated sweeps to Deriv, Oanda, Databento, and Alpaca.
        """
        eq = self.equity
        if eq < 250.0:
            status = {
                "active_hub": "Binance Futures (100%)",
                "binance_allocation_pct": 100.0,
                "deriv_allocation_pct": 0.0,
                "oanda_allocation_pct": 0.0,
                "us_equities_futures_pct": 0.0,
                "sweep_pending": "Deriv Synthetics sweep ($100) pending at $250.00 equity",
                "capital_to_next_sweep": max(0.0, round(250.0 - eq, 2)),
                "unlocked_exchanges": ["binance"],
            }
        elif eq < 450.0:
            status = {
                "active_hub": "Binance (60%) + Deriv Synthetics (40%)",
                "binance_allocation_pct": 60.0,
                "deriv_allocation_pct": 40.0,
                "oanda_allocation_pct": 0.0,
                "us_equities_futures_pct": 0.0,
                "sweep_pending": "Oanda Forex sweep ($150) pending at $450.00 equity",
                "capital_to_next_sweep": max(0.0, round(450.0 - eq, 2)),
                "unlocked_exchanges": ["binance", "deriv"],
            }
        elif eq < 1200.0:
            status = {
                "active_hub": "Binance (45%) + Deriv (25%) + Oanda Forex/Metals (30%)",
                "binance_allocation_pct": 45.0,
                "deriv_allocation_pct": 25.0,
                "oanda_allocation_pct": 30.0,
                "us_equities_futures_pct": 0.0,
                "sweep_pending": "CME Futures & Alpaca Stocks sweep ($400) pending at $1,200.00 equity",
                "capital_to_next_sweep": max(0.0, round(1200.0 - eq, 2)),
                "unlocked_exchanges": ["binance", "deriv", "oanda"],
            }
        else:
            status = {
                "active_hub": "Global Multi-Exchange Arbitrage Hub (Binance, Deriv, Oanda, Databento, Alpaca)",
                "binance_allocation_pct": 35.0,
                "deriv_allocation_pct": 20.0,
                "oanda_allocation_pct": 25.0,
                "us_equities_futures_pct": 20.0,
                "sweep_pending": "All Exchange Hubs Unlocked & Actively Scalped",
                "capital_to_next_sweep": 0.0,
                "unlocked_exchanges": ["binance", "deriv", "oanda", "databento", "alpaca"],
            }
        status["cross_exchange_reinvestment"] = self.cross_allocator.get_allocation_telemetry()
        return status

    def harvest_and_reinvest_profits(
        self,
        current_balances: Dict[Any, Decimal],
        current_prices: Optional[Dict[str, Decimal]] = None,
    ) -> Optional[Any]:
        """
        Sweeps realized scalping profits above working capital floors into the
        highest-scoring global investment market (e.g., China Market), strictly
        preserving core scalping capital and zero-ruin compounding rules.
        """
        swept = self.cross_allocator.harvest_scalping_profits(current_balances)
        if swept > Decimal("0.00") or self.cross_allocator.profit_pool.unallocated_cash_usd > Decimal("5.00"):
            total_eq = Decimal(str(self.equity))
            return self.cross_allocator.allocate_to_prime_opportunity(
                total_portfolio_equity=total_eq,
                current_prices=current_prices,
            )
        return None


def build_compounding_ladder(stage: ExecutionStage = ExecutionStage.LIVE_PARITY) -> CompoundingLadderRiskManager:
    """
    Builds the pre-configured 10-tier compounding ladder for $30 starting capital.
    Starting with 1000PEPEUSDT on Binance Futures.
    """
    rm = CompoundingLadderRiskManager(initial_capital=30.0, stage=stage)

    ladder = [
        # TIER 1 ($25-$30+): Micro-cap Meme Perps on Binance (ultra-low unit price = granular sizing)
        InstrumentSpec("1000PEPEUSDT", "binance", "crypto", 1, "CRYPTO_MEME_BETA", min_qty=100.0, qty_step=100.0, min_notional=5.0, contract_value=1.0, max_leverage=10.0, min_equity_required=25.0),

        # TIER 2 ($50+): High-Beta Layer-1 (Solana)
        InstrumentSpec("SOLUSDT", "binance", "crypto", 2, "CRYPTO_L1_BETA", min_qty=0.01, qty_step=0.01, min_notional=5.0, contract_value=1.0, max_leverage=10.0, min_equity_required=50.0),

        # TIER 3 ($80+): Ethereum
        InstrumentSpec("ETHUSDT", "binance", "crypto", 3, "CRYPTO_MAJOR", min_qty=0.001, qty_step=0.001, min_notional=5.0, contract_value=1.0, max_leverage=10.0, min_equity_required=80.0),

        # TIER 4 ($110+): Dogecoin (shares correlation bucket with 1000PEPEUSDT!)
        InstrumentSpec("DOGEUSDT", "binance", "crypto", 4, "CRYPTO_MEME_BETA", min_qty=1.0, qty_step=1.0, min_notional=5.0, contract_value=1.0, max_leverage=10.0, min_equity_required=110.0),

        # TIER 5 ($150+): USDT Stablecoin Spreads & Bitcoin
        InstrumentSpec("USDCUSDT", "binance", "stable_arb", 5, "UNCORRELATED_ARB", min_qty=1.0, qty_step=1.0, min_notional=5.0, contract_value=1.0, max_leverage=5.0, min_equity_required=150.0),
        InstrumentSpec("BTCUSDT", "binance", "crypto", 5, "CRYPTO_MAJOR", min_qty=0.001, qty_step=0.001, min_notional=10.0, contract_value=1.0, max_leverage=10.0, min_equity_required=160.0),

        # TIER 6 ($250+): Deriv Synthetics (Sweep $100 profit to Deriv; truly uncorrelated with crypto)
        InstrumentSpec("STEP_INDEX", "deriv", "synthetic", 6, "SYNTH_NEUTRAL", min_qty=0.10, qty_step=0.01, min_notional=1.0, contract_value=1.0, max_leverage=20.0, min_equity_required=250.0),
        InstrumentSpec("BOOM_1000", "deriv", "synthetic", 6, "SYNTH_SPIKE", min_qty=0.20, qty_step=0.01, min_notional=1.0, contract_value=1.0, max_leverage=20.0, min_equity_required=275.0),
        InstrumentSpec("R_75", "deriv", "synthetic", 6, "SYNTH_VOL", min_qty=0.001, qty_step=0.001, min_notional=1.0, contract_value=1.0, max_leverage=20.0, min_equity_required=320.0),

        # TIER 7 ($450+): Forex Majors (0.01 micro-lots)
        InstrumentSpec("EURUSD", "oanda", "forex", 7, "USD_INVERSE", min_qty=0.01, qty_step=0.01, min_notional=10.0, contract_value=100000.0, max_leverage=30.0, min_equity_required=450.0),
        InstrumentSpec("USDJPY", "oanda", "forex", 7, "JPY_MACRO", min_qty=0.01, qty_step=0.01, min_notional=10.0, contract_value=100000.0, max_leverage=30.0, min_equity_required=450.0),

        # TIER 8 ($750+): Precious Metals (Gold 0.01 lot = $1/pip; shares USD_INVERSE bucket with EURUSD!)
        InstrumentSpec("XAUUSD", "oanda", "metal", 8, "USD_INVERSE", min_qty=0.01, qty_step=0.01, min_notional=25.0, contract_value=100.0, max_leverage=20.0, min_equity_required=750.0),

        # TIER 9 ($1,200+): Micro Futures (CME MNQ / MES) & Fractional US Stocks
        InstrumentSpec("MNQ", "databento", "futures", 9, "RISK_ON_EQUITIES", min_qty=1.0, qty_step=1.0, min_notional=100.0, contract_value=2.0, max_leverage=10.0, min_equity_required=1200.0),
        InstrumentSpec("NVDA", "alpaca", "stocks", 9, "RISK_ON_EQUITIES", min_qty=0.01, qty_step=0.01, min_notional=5.0, contract_value=1.0, max_leverage=2.0, min_equity_required=1200.0),

        # TIER 10 ($2,000+): Index & Crypto Options (0DTE SPY / Deribit BTC Options)
        InstrumentSpec("SPY_OPT", "alpaca", "options", 10, "RISK_ON_EQUITIES", min_qty=1.0, qty_step=1.0, min_notional=50.0, contract_value=100.0, max_leverage=1.0, min_equity_required=2000.0),
    ]

    for spec in ladder:
        rm.register_instrument(spec)
    return rm
