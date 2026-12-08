"""
Consecutive Stoploss Cluster Guard (Adapted from Freqtrade StoplossGuard)
========================================================================
Monitors stoploss events across a sliding lookback window. If multiple stopouts
occur in rapid succession (e.g. 3 stoplosses within 10 minutes), trading is locked
out for a cooldown period to protect micro-capital from adverse regime whipsaws.
"""

from typing import Dict, List, Optional, Tuple
import time


class StoplossClusterGuard:
    def __init__(
        self,
        max_stoplosses: int = 3,
        lookback_window_sec: float = 600.0,    # 10 minutes rolling lookback
        cooldown_duration_sec: float = 900.0,  # 15 minutes lockout duration
        global_stop_on_limit: bool = False,    # True to halt all symbols; False per-symbol
    ):
        self.max_stoplosses = max_stoplosses
        self.lookback_window_sec = lookback_window_sec
        self.cooldown_duration_sec = cooldown_duration_sec
        self.global_stop_on_limit = global_stop_on_limit

        self._stoploss_history: Dict[str, List[float]] = {}
        self._locked_until: Dict[str, float] = {}
        self._global_locked_until: float = 0.0
        self._total_locks_triggered = 0

    def _clean_history(self, symbol: str, current_time: float) -> List[float]:
        history = self._stoploss_history.get(symbol, [])
        cutoff = current_time - self.lookback_window_sec
        valid = [t for t in history if t > cutoff]
        self._stoploss_history[symbol] = valid
        return valid

    def on_stoploss(self, symbol: str, timestamp: Optional[float] = None) -> bool:
        """
        Records a stoploss event for a symbol.
        Returns True if the event triggered a new cooldown lockout.
        """
        ts = timestamp if timestamp is not None else time.time()

        if symbol not in self._stoploss_history:
            self._stoploss_history[symbol] = []
        self._stoploss_history[symbol].append(ts)

        recent_stops = self._clean_history(symbol, ts)

        if len(recent_stops) >= self.max_stoplosses:
            lock_end = ts + self.cooldown_duration_sec
            self._locked_until[symbol] = lock_end
            if self.global_stop_on_limit:
                self._global_locked_until = lock_end

            self._total_locks_triggered += 1
            # Clear history after locking to reset counter
            self._stoploss_history[symbol] = []
            return True

        return False

    def is_locked(self, symbol: str, timestamp: Optional[float] = None) -> Tuple[bool, float]:
        """
        Checks whether a symbol (or the global account) is currently in stoploss cooldown.
        Returns:
            (is_locked: bool, remaining_seconds: float)
        """
        ts = timestamp if timestamp is not None else time.time()

        # 1. Global lock check
        if self._global_locked_until > ts:
            remaining = self._global_locked_until - ts
            return True, remaining

        # 2. Local symbol lock check
        symbol_lock = self._locked_until.get(symbol, 0.0)
        if symbol_lock > ts:
            remaining = symbol_lock - ts
            return True, remaining

        return False, 0.0

    def reset(self, symbol: Optional[str] = None) -> None:
        """Manually unlocks a symbol or all symbols."""
        if symbol:
            self._stoploss_history.pop(symbol, None)
            self._locked_until.pop(symbol, None)
        else:
            self._stoploss_history.clear()
            self._locked_until.clear()
            self._global_locked_until = 0.0

    @property
    def total_locks_triggered(self) -> int:
        return self._total_locks_triggered
