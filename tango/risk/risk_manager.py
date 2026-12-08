"""
Non-Bypassable Risk Management Engine with Reading B Capital Allocation.
Applies an 8-stage rule chain where the first rejection halts execution.
"""

from __future__ import annotations
import logging
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Any

from tango.core.enums import (
    RiskDecisionType,
    CapitalState,
    OrderSide,
    OrderType,
    ExchangeId,
    AssetClass,
)
from tango.core.models import (
    Signal,
    RiskDecision,
    Position,
    Portfolio,
    CapitalAllocation,
    utc_now,
)
from tango.storage.repository import Repository

logger = logging.getLogger("tango.risk")


import math
from dataclasses import dataclass, field
from enum import Enum


from tango.risk.compounding_risk_manager import (
    ExecutionStage,
    InstrumentSpec,
    OpenPosition,
    TradeApproval,
    CompoundingLadderRiskManager,
    build_compounding_ladder,
)


class MultiExchangeRiskManager(CompoundingLadderRiskManager):
    """
    $30 Base Capital Stage-Aware Risk, Granularity Filter & Automated 10-Tier Compounding Ladder.
    Preloads the official 10-tier ladder starting at $30 with 1000PEPEUSDT on Binance Futures.
    """

    def __init__(
        self,
        initial_capital: float = 30.0,
        stage: ExecutionStage = ExecutionStage.LIVE_PARITY,
        base_risk_pct: float = 0.015,       # 1.5% ($0.45 on $30)
        max_portfolio_heat: float = 0.045,  # Max 4.5% total open risk ($1.35 on $30)
        max_bucket_heat: float = 0.025,     # Max 2.5% risk in correlated assets ($0.75 on $30)
        daily_dd_limit: float = 0.06,       # 6% daily loss circuit breaker ($1.80 on $30)
        max_drawdown_halt: float = 0.25,    # 25% peak-to-trough hard kill switch
    ):
        super().__init__(
            initial_capital=initial_capital,
            stage=stage,
            base_risk_pct=base_risk_pct,
            max_portfolio_heat=max_portfolio_heat,
            max_bucket_heat=max_bucket_heat,
            daily_dd_limit=daily_dd_limit,
            max_drawdown_halt=max_drawdown_halt,
        )
        self._register_default_specs()

    def _register_default_specs(self) -> None:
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
            self.register_instrument(spec)


class RiskLimits:
    def __init__(
        self,
        max_daily_loss_pct: float = 3.0,       # Circuit breaker triggers at 3% daily drawdown
        max_consecutive_losses: int = 4,        # Halts if 4 losses in a row occur
        max_concurrent_positions: int = 9,      # Hard cap of 9 positions system-wide
        max_symbol_exposure_pct: float = 15.0,  # Max 15% equity in any single asset
        max_leverage_crypto: float = 5.0,
        max_leverage_metals: float = 20.0,
        max_leverage_forex: float = 30.0,
        max_latency_ms: float = 250.0,          # Reject stale scalping signals > 250ms
        min_holding_time_sec: float = 60.0,     # Anti-toxic-flow / anti-sniping retail broker guard
        probation_loss_threshold_pct: float = 2.0,  # 2% loss triggers probation (Reading B)
        hard_stop_loss_pct: float = 5.0,        # 5% total probation loss causes suspension
        probation_multiplier: float = 0.25,     # 0.25x sizing during probation
        probation_recovery_ratio: float = 3.0,  # Must earn 3x triggering loss to graduate
        kelly_fraction: float = 0.25,           # Quarter-Kelly mathematical growth governor
        daily_profit_target_pct: float = 2.0,   # Disciplined realistic daily profit cap (2.0% daily compounding lock)
        ugx_usd_rate: float = 3700.0,           # Standard Ugandan Shillings exchange rate
        study_safe_mode: bool = False,          # Protects student capital by pausing entries during rollover (21-23 UTC)
        max_daily_retail_gain_usd: float = 800.0, # Caps daily retail gain to avoid AML freezes on unverified personal accounts
    ):
        self.max_daily_loss_pct = max_daily_loss_pct
        self.max_consecutive_losses = max_consecutive_losses
        self.max_concurrent_positions = max_concurrent_positions
        self.max_symbol_exposure_pct = max_symbol_exposure_pct
        self.max_leverage_crypto = max_leverage_crypto
        self.max_leverage_metals = max_leverage_metals
        self.max_leverage_forex = max_leverage_forex
        self.max_latency_ms = max_latency_ms
        self.min_holding_time_sec = min_holding_time_sec
        self.probation_loss_threshold_pct = probation_loss_threshold_pct
        self.hard_stop_loss_pct = hard_stop_loss_pct
        self.probation_multiplier = probation_multiplier
        self.probation_recovery_ratio = probation_recovery_ratio
        self.kelly_fraction = kelly_fraction
        self.daily_profit_target_pct = daily_profit_target_pct
        self.ugx_usd_rate = ugx_usd_rate
        self.study_safe_mode = study_safe_mode
        self.max_daily_retail_gain_usd = max_daily_retail_gain_usd


def calculate_fractional_kelly_cap(
    win_rate: float = 0.55,
    payoff_ratio: float = 2.0,
    fraction: float = 0.25,
) -> Decimal:
    """
    Computes Quarter-Kelly fraction (Kelly Criterion).
    f* = (p * b - (1 - p)) / b
    f_quarter = max(0.01, min(0.15, f* * fraction))
    Protects against gambler's ruin and excessive drawdown.
    """
    if payoff_ratio <= 0:
        return Decimal("0.05")
    full_kelly = (win_rate * payoff_ratio - (1.0 - win_rate)) / payoff_ratio
    if full_kelly <= 0:
        return Decimal("0.01")
    f_adj = max(0.01, min(0.15, full_kelly * fraction))
    return Decimal(str(round(f_adj, 4)))


class RiskManager:
    def __init__(self, repo: Repository, limits: Optional[RiskLimits] = None, news_router: Optional[Any] = None):
        self.repo = repo
        self.limits = limits or RiskLimits()
        self._news_router = news_router
        self._kill_switch_active: bool = False
        self._circuit_breaker_active: bool = False
        self._consecutive_losses: int = 0
        self._daily_realized_loss: Decimal = Decimal("0")
        self._daily_realized_profit: Decimal = Decimal("0")
        self._daily_profit_locked: bool = False
        self._daily_loss_reset_day = utc_now().day
        self.multi_risk = MultiExchangeRiskManager(initial_capital=30.0)

    def set_news_router(self, news_router: Any) -> None:
        self._news_router = news_router

    @property
    def is_daily_profit_locked(self) -> bool:
        return self._daily_profit_locked

    @property
    def daily_realized_profit(self) -> Decimal:
        return self._daily_realized_profit

    def activate_kill_switch(self, reason: str = "Manual Operator Emergency Trigger") -> None:
        self._kill_switch_active = True
        self.repo.record_risk_event(
            decision=RiskDecisionType.CIRCUIT_BREAKER.value,
            strategy_id=None,
            symbol=None,
            reason=f"EMERGENCY KILL SWITCH ACTIVATED: {reason}",
        )
        logger.critical(f"[RISK EMERGENCY] Kill switch activated! {reason}")

    def deactivate_kill_switch(self) -> None:
        self._kill_switch_active = False
        logger.warning("[RISK] Emergency kill switch deactivated by operator.")

    @property
    def is_kill_switch_active(self) -> bool:
        return self._kill_switch_active

    def evaluate_signal(
        self,
        signal: Signal,
        portfolio: Portfolio,
        current_price: Decimal,
        market_latency_ms: float = 10.0,
        current_atr: Optional[Decimal] = None,
    ) -> RiskDecision:
        """
        Executes the non-bypassable 8-stage rule chain.
        First rejection immediately returns a REJECTED or CIRCUIT_BREAKER decision.
        """
        strat_id = signal.strategy_id
        symbol = signal.symbol
        qty = signal.desired_quantity

        # Determine if closing existing position
        pos_key = f"{symbol}:{signal.exchange.value if hasattr(signal.exchange, 'value') else signal.exchange}"
        is_closing = False
        if pos_key in portfolio.positions:
            existing_pos = portfolio.positions[pos_key]
            if existing_pos.side != signal.side:
                is_closing = True

        # Rule 1: Emergency Kill Switch
        if self._kill_switch_active:
            reason = "REJECTED: Global Emergency Kill Switch is ACTIVE."
            self.repo.record_risk_event(RiskDecisionType.CIRCUIT_BREAKER.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.CIRCUIT_BREAKER, Decimal("0"), qty, reason)

        # Rule 1b: F5 Student Daily Profit Lock ("Bank the Win" Rule)
        # Protects high profits once target is reached, preventing giveback and overtrading
        if self._daily_profit_locked:
            reason = f"LOCKED: Daily profit target (+{self.limits.daily_profit_target_pct}%) achieved! Capital locked for the day."
            self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 1c: Study-Safe Liquidity Rollover Guard (21:00 - 23:00 UTC / 00:00 - 02:00 EAT)
        # Protects student capital while studying/sleeping against spread widening
        current_hour_utc = utc_now().hour
        if self.limits.study_safe_mode and (current_hour_utc == 21 or current_hour_utc == 22):
            if not is_closing:
                reason = "REJECTED: Study-Safe Mode active. Rollover spread widening protection (21:00-23:00 UTC). Entries paused."
                self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
                return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 1d: ForexFactory Red-Folder & Macro Regime Risk Gate (Zero-API Cached)
        # Automatically halts new entries or resizes orders without calling external APIs during live trading
        if self._news_router is not None and not is_closing:
            rf_status = self._news_router.get_red_folder_action(symbol)
            if rf_status.is_halted:
                reason = f"REJECTED: ForexFactory Red-Folder '{rf_status.event_name}' in progress. Scalping entries halted."
                self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
                return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)
            
            # Check broader macro risk gate (Central Bank emergency, Geopolitical shock)
            if hasattr(self._news_router, "get_regime_risk_gate"):
                regime_gate = self._news_router.get_regime_risk_gate(symbol)
                if not regime_gate.is_permitted:
                    reason = f"REJECTED: Macro Risk Gate ({regime_gate.regime}) - {regime_gate.reason}"
                    self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
                    return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)
                elif regime_gate.max_position_multiplier < 1.0 and rf_status.spread_multiplier <= 1.0:
                    qty = (qty * Decimal(str(regime_gate.max_position_multiplier))).quantize(Decimal("0.0001"))

            if rf_status.spread_multiplier > 1.0:
                # During pre-release spread widening window, reduce scalper sizing by 50%
                qty = (qty * Decimal("0.5")).quantize(Decimal("0.0001"))

        # Rule 1e: $30 Micro-Capital Granularity & Correlation Heat Gate
        # Blocks instruments whose minimum contract size exceeds safe dollar risk on small accounts
        if not is_closing:
            eq_val = float(portfolio.total_equity_usdt) if portfolio.total_equity_usdt > Decimal("0") else self.multi_risk.equity
            self.multi_risk.update_equity(eq_val)
            norm_s = symbol.replace("/", "").replace("_", "").upper()
            spec = self.multi_risk.specs.get(symbol) or self.multi_risk.specs.get(norm_s)
            if spec and eq_val < spec.min_equity_required:
                reason = f"REJECTED: Account equity ${eq_val:.2f} below ${spec.min_equity_required:.2f} floor for {symbol} (Tier {spec.tier_order} ladder gate)."
                self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
                return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 2: Daily Drawdown Circuit Breaker & Consecutive Losses
        now_day = utc_now().day
        if now_day != self._daily_loss_reset_day:
            self._daily_realized_loss = Decimal("0")
            self._daily_realized_profit = Decimal("0")
            self._daily_profit_locked = False
            self._daily_loss_reset_day = now_day

        equity = portfolio.total_equity_usdt
        if equity > 0:
            daily_loss_pct = float((self._daily_realized_loss / equity) * Decimal("100"))
            if daily_loss_pct >= self.limits.max_daily_loss_pct:
                reason = f"REJECTED: Daily loss {daily_loss_pct:.2f}% breached max daily drawdown ({self.limits.max_daily_loss_pct}%)."
                self.repo.record_risk_event(RiskDecisionType.CIRCUIT_BREAKER.value, strat_id, symbol, reason)
                return RiskDecision(RiskDecisionType.CIRCUIT_BREAKER, Decimal("0"), qty, reason)

        if self._consecutive_losses >= self.limits.max_consecutive_losses:
            reason = f"REJECTED: Consecutive losses ({self._consecutive_losses}) hit threshold ({self.limits.max_consecutive_losses}). Cooldown enforced."
            self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 3: Max Concurrent Positions Cap (Hard cap = 9)
        active_positions = len(portfolio.positions)
        if not is_closing and active_positions >= self.limits.max_concurrent_positions:
            reason = f"REJECTED: Position cap reached ({active_positions}/{self.limits.max_concurrent_positions}). Signal rejected."
            self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 4: Latency Guard (anti-stale scalping signals)
        if market_latency_ms > self.limits.max_latency_ms:
            reason = f"REJECTED: Signal latency {market_latency_ms:.1f}ms exceeds {self.limits.max_latency_ms}ms threshold."
            self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 4b: Retail Broker Minimum Holding Time Guard (Anti-Sniping / Anti-Toxic Flow)
        # Prevents micro-second/sub-minute closes that trigger retail CFD broker Dealing Desk account freezes
        if is_closing and pos_key in portfolio.positions:
            existing_pos = portfolio.positions[pos_key]
            holding_seconds = (utc_now() - existing_pos.opened_at).total_seconds()
            is_retail_venue = (signal.exchange == ExchangeId.EXNESS) or (
                hasattr(signal.exchange, "value") and signal.exchange.value == "exness"
            )
            if is_retail_venue and holding_seconds < self.limits.min_holding_time_sec:
                reason = (
                    f"REJECTED: Minimum holding time not satisfied ({holding_seconds:.1f}s < "
                    f"{self.limits.min_holding_time_sec:.0f}s). Signal held to prevent broker toxic flow / sniping freeze."
                )
                self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
                return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Rule 5: Reading B Capital Allocation State Check
        cap_state = self.repo.get_capital_allocation(strat_id)
        port_state = self.repo.get_capital_allocation(None)

        if cap_state.state == CapitalState.SUSPENDED:
            reason = f"REJECTED: Strategy '{strat_id}' is SUSPENDED under Reading B risk rules. Manual review required."
            self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        if port_state.state == CapitalState.SUSPENDED:
            reason = "REJECTED: Portfolio is SUSPENDED under Reading B risk rules."
            self.repo.record_risk_event(RiskDecisionType.REJECTED.value, strat_id, symbol, reason)
            return RiskDecision(RiskDecisionType.REJECTED, Decimal("0"), qty, reason)

        # Determine size multiplier
        effective_multiplier = min(cap_state.size_multiplier, port_state.size_multiplier)

        # Rule 6: Sizing & Concentration Cap (Governed by Fractional Kelly Criterion)
        approved_qty = qty * effective_multiplier
        if current_price > Decimal("0") and equity > Decimal("0"):
            proposed_notional = approved_qty * current_price
            kelly_pct = calculate_fractional_kelly_cap(fraction=self.limits.kelly_fraction)
            exposure_limit_pct = Decimal(str(self.limits.max_symbol_exposure_pct / 100.0))
            effective_cap_pct = max(Decimal("0.05"), min(exposure_limit_pct, kelly_pct))
            max_allowed_notional = equity * effective_cap_pct
            if proposed_notional > max_allowed_notional:
                approved_qty = max_allowed_notional / current_price
                logger.info(f"[RISK] Sized down {symbol} order from {qty} to {approved_qty} due to concentration/Kelly limit.")

        # Rule 7: Synthetic Stop-Loss and Take-Profit brackets (Risk-Reward >= 1:2.5)
        atr = current_atr or (current_price * Decimal("0.005"))
        if signal.side == OrderSide.LONG:
            stop_price = current_price - (atr * Decimal("1.5"))
            take_profit_price = current_price + (atr * Decimal("3.75"))
        else:
            stop_price = current_price + (atr * Decimal("1.5"))
            take_profit_price = current_price - (atr * Decimal("3.75"))

        decision_type = RiskDecisionType.RESIZED if approved_qty < qty else RiskDecisionType.APPROVED
        reason = f"Signal approved. Sizing multiplier {effective_multiplier:.2f}x applied."
        if cap_state.state == CapitalState.PROBATION:
            reason += f" [PROBATION: {cap_state.recovered_profit}/{cap_state.recovery_target} USDT recovered]"

        self.repo.record_risk_event(decision_type.value, strat_id, symbol, reason)

        return RiskDecision(
            decision=decision_type,
            approved_quantity=round(approved_qty, 6),
            original_quantity=qty,
            reason=reason,
            multiplier_applied=effective_multiplier,
            stop_price=round(stop_price, 4),
            take_profit_price=round(take_profit_price, 4),
        )

    def on_position_closed(
        self,
        strategy_id: Optional[str],
        realized_pnl: Decimal,
        allocated_capital: Decimal,
    ) -> None:
        """
        Reading B Trigger and Recovery Logic (Spec Section 8.2).
        Strictly reduces size upon loss and requires 3x earned profit to graduate back to normal.
        Never increases position size to chase a loss.
        """
        # Update consecutive loss counter & daily loss
        if realized_pnl < Decimal("0"):
            self._consecutive_losses += 1
            self._daily_realized_loss += abs(realized_pnl)
            self.repo.update_strategy_confidence(strategy_id, is_win=False) if strategy_id else None
        else:
            self._consecutive_losses = 0
            self._daily_realized_profit += realized_pnl
            self.repo.update_strategy_confidence(strategy_id, is_win=True) if strategy_id else None
            # Check F5 Student Daily Profit Lock threshold
            if allocated_capital > Decimal("0"):
                profit_pct = float((self._daily_realized_profit / allocated_capital) * Decimal("100"))
                if profit_pct >= self.limits.daily_profit_target_pct:
                    self._daily_profit_locked = True
                    logger.info(
                        f"[PROFIT LOCK] F5 Student daily target (+{profit_pct:.2f}% >= +{self.limits.daily_profit_target_pct}%) "
                        f"reached! Realized profit: ${self._daily_realized_profit:.2f} "
                        f"({float(self._daily_realized_profit) * self.limits.ugx_usd_rate:,.0f} UGX). Locking for today."
                    )

        # Process per-strategy and whole-portfolio Reading B states
        for sid in [strategy_id, None]:
            cap_state = self.repo.get_capital_allocation(sid)

            if realized_pnl < Decimal("0"):
                loss = abs(realized_pnl)
                loss_pct = float((loss / max(Decimal("1.0"), allocated_capital)) * Decimal("100"))

                if cap_state.state == CapitalState.NORMAL:
                    if loss_pct >= self.limits.probation_loss_threshold_pct:
                        cap_state.state = CapitalState.PROBATION
                        cap_state.size_multiplier = Decimal(str(self.limits.probation_multiplier))
                        cap_state.triggering_loss = loss
                        cap_state.recovery_target = loss * Decimal(str(self.limits.probation_recovery_ratio))
                        cap_state.recovered_profit = Decimal("0")
                        cap_state.entered_state_at = utc_now()
                        logger.warning(
                            f"[READING B PROBATION] Strategy {sid or 'PORTFOLIO'} placed in PROBATION. "
                            f"Multiplier cut to {cap_state.size_multiplier}x. Target to earn: {cap_state.recovery_target} USDT"
                        )
                elif cap_state.state == CapitalState.PROBATION:
                    # Check hard stop breach during probation
                    if (cap_state.triggering_loss or Decimal("0")) + loss >= allocated_capital * Decimal(str(self.limits.hard_stop_loss_pct / 100.0)):
                        cap_state.state = CapitalState.SUSPENDED
                        logger.critical(
                            f"[READING B SUSPENDED] Strategy {sid or 'PORTFOLIO'} breached hard stop! SUSPENDED."
                        )

            elif cap_state.state == CapitalState.PROBATION and realized_pnl > Decimal("0"):
                cap_state.recovered_profit += realized_pnl
                logger.info(
                    f"[READING B PROGRESS] Strategy {sid or 'PORTFOLIO'} recovered {realized_pnl} USDT. "
                    f"Total: {cap_state.recovered_profit}/{cap_state.recovery_target}"
                )
                if cap_state.recovery_target and cap_state.recovered_profit >= cap_state.recovery_target:
                    cap_state.state = CapitalState.NORMAL
                    cap_state.size_multiplier = Decimal("1.0")
                    cap_state.triggering_loss = None
                    cap_state.recovery_target = None
                    cap_state.recovered_profit = Decimal("0")
                    logger.info(
                        f"[READING B GRADUATION] Strategy {sid or 'PORTFOLIO'} successfully demonstrated 3x recovery! "
                        f"Restored to NORMAL 1.0x sizing."
                    )

            self.repo.save_capital_allocation(cap_state)
