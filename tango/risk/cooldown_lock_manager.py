"""
Post-Trade Cooldown Lock Manager (Adapted from Freqtrade CooldownPeriod)
========================================================================
Imforces an automated resting lockout period on a symbol immediately upon trade
closing. Prevents algorithms from revenge trading or re-entering into a continuation
dump immediately after exiting.
"""

from typing import Dict, Optional, Tuple
import time


class CooldownLockManager:
    def __init__(
        self,
        default_cooldown_sec: float = 30.0,
        stoploss_cooldown_sec: float = 120.0,
    ):
        self.default_cooldown_sec = default_cooldown_sec
        self.stoploss_cooldown_sec = stoploss_cooldown_sec

        # symbol -> (unlock_timestamp, reason)
        self._locks: Dict[str, Tuple[float, str]] = {}
        self._total_locks_applied = 0

    def lock_symbol(
        self,
        symbol: str,
        duration_sec: Optional[float] = None,
        reason: str = "MANUAL_LOCK",
        timestamp: Optional[float] = None,
    ) -> float:
        """Applies a lockout duration to a symbol."""
        ts = timestamp if timestamp is not None else time.time()
        duration = duration_sec if duration_sec is not None else self.default_cooldown_sec
        unlock_time = ts + duration
        self._locks[symbol] = (unlock_time, reason)
        self._total_locks_applied += 1
        return unlock_time

    def on_trade_exit(
        self,
        symbol: str,
        exit_reason: str,
        timestamp: Optional[float] = None,
    ) -> float:
        """
        Automatically called on trade close to apply cooldown.
        Uses extended cooldown if the exit was caused by a Stop Loss.
        """
        ts = timestamp if timestamp is not None else time.time()
        s_upper = exit_reason.upper()

        if "STOP_LOSS" in s_upper or "STOPLOSS" in s_upper:
            duration = self.stoploss_cooldown_sec
            reason = f"POST_STOPLOSS_COOLDOWN ({duration}s)"
        else:
            duration = self.default_cooldown_sec
            reason = f"POST_EXIT_COOLDOWN ({duration}s)"

        return self.lock_symbol(symbol=symbol, duration_sec=duration, reason=reason, timestamp=ts)

    def is_locked(
        self,
        symbol: str,
        timestamp: Optional[float] = None,
    ) -> Tuple[bool, float, str]:
        """
        Checks if a symbol is actively locked out.
        Returns:
            (is_locked: bool, remaining_seconds: float, reason: str)
        """
        ts = timestamp if timestamp is not None else time.time()
        lock_info = self._locks.get(symbol)
        if not lock_info:
            return False, 0.0, ""

        unlock_ts, reason = lock_info
        if unlock_ts > ts:
            return True, unlock_ts - ts, reason

        # Expired lock -> cleanup
        self._locks.pop(symbol, None)
        return False, 0.0, ""

    def unlock(self, symbol: str) -> None:
        """Explicitly unlocks a symbol."""
        self._locks.pop(symbol, None)

    def get_active_locks(self, timestamp: Optional[float] = None) -> Dict[str, Dict]:
        """Returns all currently active locks."""
        ts = timestamp if timestamp is not None else time.time()
        active = {}
        for sym, (unlock_ts, reason) in list(self._locks.items()):
            if unlock_ts > ts:
                active[sym] = {
                    "remaining_sec": round(unlock_ts - ts, 1),
                    "unlock_ts": unlock_ts,
                    "reason": reason,
                }
            else:
                self._locks.pop(sym, None)
        return active
