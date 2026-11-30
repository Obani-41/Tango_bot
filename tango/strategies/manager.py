"""
Strategy Manager and Orchestrator.
Manages all active strategy instances, handles the 3-tier promotion lifecycle,
and feeds market events into strategies.
"""

from __future__ import annotations
import asyncio
import logging
from typing import Dict, List, Optional, Any

from tango.core.enums import LifecycleState, StrategyArchetype
from tango.core.models import Bar, Tick, OrderBook, Signal, Fill
from tango.storage.repository import Repository
from tango.strategies.base import Strategy
from tango.strategies.regime_detector import QuantitativeRegimeDetector
from tango.strategies.signal_combiner import WeightedSignalCombiner

logger = logging.getLogger("tango.strategies.manager")


class StrategyManager:
    def __init__(self, repo: Repository, regime_detector: QuantitativeRegimeDetector):
        self.repo = repo
        self.regime_detector = regime_detector
        self.combiner = WeightedSignalCombiner(regime_detector)
        self.strategies: Dict[str, Strategy] = {}

    def register_strategy(self, strategy: Strategy, lifecycle: LifecycleState = LifecycleState.WARMING_UP) -> None:
        strategy.lifecycle_state = lifecycle
        if lifecycle in (LifecycleState.SHADOW, LifecycleState.LIVE):
            strategy.on_start()
        self.strategies[strategy.strategy_id] = strategy

        # Persist strategy record
        self.repo.save_strategy(
            strategy_id=strategy.strategy_id,
            display_name=strategy.display_name,
            archetype=strategy.archetype.value,
            source_type="native",
        )
        self.repo.save_strategy_version(
            strategy_id=strategy.strategy_id,
            version_label="v1.0",
            source_code="# Native compiled core strategy",
            param_schema={},
            params=strategy.params,
            static_analysis_passed=True,
            sandbox_test_passed=True,
            backtest_gate_passed=True,
            lifecycle_state=lifecycle.value,
        )
        logger.info(f"[STRATEGY MANAGER] Registered {strategy.strategy_id} ({lifecycle.value})")

    def set_lifecycle(self, strategy_id: str, new_state: LifecycleState) -> None:
        if strategy_id in self.strategies:
            strat = self.strategies[strategy_id]
            strat.lifecycle_state = new_state
            if new_state in (LifecycleState.SHADOW, LifecycleState.LIVE):
                strat.on_start()
            else:
                strat.on_stop()
            self.repo.update_strategy_lifecycle(strategy_id, new_state.value)
            logger.info(f"[STRATEGY MANAGER] Set {strategy_id} to {new_state.value}")

    def on_tick(self, tick: Tick) -> List[Signal]:
        raw_signals: List[Signal] = []
        for strat in self.strategies.values():
            if strat._is_active and tick.symbol in strat.symbols:
                sig = strat.on_tick(tick)
                if sig:
                    # If in SHADOW mode, log signal for confidence tracking without live trading
                    if strat.lifecycle_state == LifecycleState.SHADOW:
                        logger.info(f"[SHADOW SIGNAL] {strat.strategy_id} on {tick.symbol}: {sig.side.value} {sig.desired_quantity}")
                    elif strat.lifecycle_state == LifecycleState.LIVE:
                        raw_signals.append(sig)
        return raw_signals

    def on_order_book(self, book: OrderBook) -> List[Signal]:
        raw_signals: List[Signal] = []
        for strat in self.strategies.values():
            if strat._is_active and book.symbol in strat.symbols:
                sig = strat.on_order_book(book)
                if sig:
                    if strat.lifecycle_state == LifecycleState.SHADOW:
                        logger.info(f"[SHADOW SIGNAL] {strat.strategy_id} on {book.symbol}: {sig.side.value}")
                    elif strat.lifecycle_state == LifecycleState.LIVE:
                        raw_signals.append(sig)
        return raw_signals

    def on_bar(self, bar: Bar) -> List[Signal]:
        self.regime_detector.update(bar)
        raw_signals: List[Signal] = []
        for strat in self.strategies.values():
            if strat._is_active and bar.symbol in strat.symbols:
                sig = strat.on_bar(bar)
                if sig:
                    if strat.lifecycle_state == LifecycleState.SHADOW:
                        logger.info(f"[SHADOW SIGNAL] {strat.strategy_id} on {bar.symbol}: {sig.side.value}")
                    elif strat.lifecycle_state == LifecycleState.LIVE:
                        raw_signals.append(sig)
        return raw_signals

    def on_fill(self, fill: Fill) -> None:
        for strat in self.strategies.values():
            strat.on_fill(fill)

    def get_all_states(self) -> List[Dict[str, Any]]:
        return [strat.get_state() for strat in self.strategies.values()]
