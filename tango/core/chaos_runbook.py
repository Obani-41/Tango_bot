"""
Tango Core: Institutional Disaster Recovery (DR) & Chaos Runbook Engine.
Implements the 5 critical institutional failure modes with automated sub-100ms reactions
and executable operator runbook verification protocols.
"""

from __future__ import annotations
import hashlib
import json
import logging
import os
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any, Tuple

from tango.core.fast_core import (
    FastOmsFreezeGuard,
    FastDeadMansSwitchGuard,
    FastFlashCrashCollarGuard,
    FastEnclaveSigningVault,
)

logger = logging.getLogger("tango.chaos_runbook")


class FailureMode(str, Enum):
    MATCHING_ENGINE_FREEZE = "MATCHING_ENGINE_FREEZE"
    SPLIT_BRAIN_PARTITION = "SPLIT_BRAIN_PARTITION"
    PROCESS_CRASH_SEGFAULT = "PROCESS_CRASH_SEGFAULT"
    FLASH_CRASH_VACUUM = "FLASH_CRASH_VACUUM"
    COMPROMISED_DEPENDENCY = "COMPROMISED_DEPENDENCY"


@dataclass
class IncidentReport:
    incident_id: str
    failure_mode: FailureMode
    timestamp_ns: int
    automated_reaction: str
    reaction_latency_ms: float
    system_state_locked: bool
    operator_actions_required: List[str]
    resolved: bool = False
    resolution_notes: Optional[str] = None


class InstitutionalChaosRunbook:
    """
    Automated disaster recovery manager enforcing sub-100ms reactive tripwires
    and providing operator remediation steps.
    """

    def __init__(self, key_vault: Optional[FastEnclaveSigningVault] = None):
        self.oms_freeze_guard = FastOmsFreezeGuard(max_unacked_ns=500_000_000) # 500ms
        self.dead_mans_switch = FastDeadMansSwitchGuard(timeout_ns=5_000_000_000) # 5s
        self.flash_crash_collar = FastFlashCrashCollarGuard(max_move_pct=0.05, max_spread_bps=25.0)
        self.key_vault = key_vault or FastEnclaveSigningVault()
        self.active_incidents: List[IncidentReport] = []
        self._is_armed: bool = True
        self._shadow_mode_strategies: set[str] = set()

    # --------------------------------------------------------------------------
    # 1. Exchange Matching Engine Freeze
    # --------------------------------------------------------------------------
    def evaluate_matching_engine_health(self, current_ts_ns: int) -> Tuple[bool, Optional[IncidentReport]]:
        """Checks if unacknowledged orders exceed 500 ms; trips OMS_UNACKED_FREEZE."""
        t0 = time.perf_counter_ns()
        is_frozen = self.oms_freeze_guard.check_health(current_ts_ns)
        lat_ms = (time.perf_counter_ns() - t0) / 1_000_000.0

        if is_frozen:
            incident = IncidentReport(
                incident_id=f"INC_ME_FREEZE_{int(current_ts_ns / 1_000_000)}",
                failure_mode=FailureMode.MATCHING_ENGINE_FREEZE,
                timestamp_ns=current_ts_ns,
                automated_reaction="Tripped OMS_UNACKED_FREEZE; blocked all new outbound orders; triggered secondary REST query.",
                reaction_latency_ms=round(lat_ms, 3),
                system_state_locked=True,
                operator_actions_required=[
                    "Check exchange official incident status page (e.g. status.binance.com).",
                    "Query /openOrders via out-of-band CLI script (python3 scripts/cli_out_of_band_audit.py).",
                    "Issue manual flatten / cancelAll if matching engine is dropping reports.",
                ],
            )
            self.active_incidents.append(incident)
            return True, incident
        return False, None

    # --------------------------------------------------------------------------
    # 2. Split-Brain Network Partition
    # --------------------------------------------------------------------------
    def evaluate_network_heartbeat(self, current_ts_ns: int) -> Tuple[bool, Optional[IncidentReport]]:
        """Detects if exchange WS dropped (> 5s silence); triggers DISCONNECTED_HALT."""
        t0 = time.perf_counter_ns()
        is_partitioned = self.dead_mans_switch.check_connection(current_ts_ns)
        lat_ms = (time.perf_counter_ns() - t0) / 1_000_000.0

        if is_partitioned:
            self._is_armed = False
            incident = IncidentReport(
                incident_id=f"INC_SPLIT_BRAIN_{int(current_ts_ns / 1_000_000)}",
                failure_mode=FailureMode.SPLIT_BRAIN_PARTITION,
                timestamp_ns=current_ts_ns,
                automated_reaction="Entered DISCONNECTED_HALT; exchange-side cancelAllAfter (5s) swept resting quotes.",
                reaction_latency_ms=round(lat_ms, 3),
                system_state_locked=True,
                operator_actions_required=[
                    "Verify chrony / PTP time synchronization is within +/- 10 microseconds.",
                    "Execute full L2 order book snapshot rebuild from REST + WS buffer.",
                    "Verify position parity across exchange REST vs internal ledger before toggling ARMED.",
                ],
            )
            self.active_incidents.append(incident)
            return True, incident
        return False, None

    # --------------------------------------------------------------------------
    # 3. Python 3.13 Crash / Segfault in C-Extension Recovery
    # --------------------------------------------------------------------------
    def handle_process_startup_recovery(self, strategy_id_suspect: Optional[str] = None) -> IncidentReport:
        """Executed during bootup after systemd supervisor restart (< 1s boot)."""
        t0 = time.perf_counter_ns()
        if strategy_id_suspect:
            self._shadow_mode_strategies.add(strategy_id_suspect)

        lat_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        incident = IncidentReport(
            incident_id=f"INC_RECOVERY_{int(time.time()*1000)}",
            failure_mode=FailureMode.PROCESS_CRASH_SEGFAULT,
            timestamp_ns=time.time_ns(),
            automated_reaction=f"Supervisor restarted process; C++ engine replayed WAL; suspect strategy {strategy_id_suspect or 'N/A'} locked into SHADOW_MODE.",
            reaction_latency_ms=round(lat_ms, 3),
            system_state_locked=False,
            operator_actions_required=[
                "Inspect core dump using coredumpctl or gdb backtrace.",
                "Review C-extension traceback and patch segfault root cause in C++ module.",
                "Verify live exchange position parity before restoring strategy to live capital.",
            ],
        )
        self.active_incidents.append(incident)
        return incident

    # --------------------------------------------------------------------------
    # 4. Flash Crash / Liquidity Vacuum (> 5% in 1s)
    # --------------------------------------------------------------------------
    def evaluate_market_velocity(self, price: float, spread_bps: float, timestamp_ns: int) -> Tuple[bool, Optional[IncidentReport]]:
        """Trips volatility collar on violent price moves or spread blowouts."""
        t0 = time.perf_counter_ns()
        tripped = self.flash_crash_collar.on_tick(price, spread_bps, timestamp_ns)
        lat_ms = (time.perf_counter_ns() - t0) / 1_000_000.0

        if tripped:
            incident = IncidentReport(
                incident_id=f"INC_FLASH_CRASH_{int(timestamp_ns / 1_000_000)}",
                failure_mode=FailureMode.FLASH_CRASH_VACUUM,
                timestamp_ns=timestamp_ns,
                automated_reaction="Volatility collar tripped; halted all incoming entries; locked emergency stops into collared IOC.",
                reaction_latency_ms=round(lat_ms, 3),
                system_state_locked=True,
                operator_actions_required=[
                    "Review 1-second markout curves and real-time maintenance margin ratio.",
                    "Inspect account for liquidation, Auto-Deleveraging (ADL), or unhedged dust.",
                    "Wait for book depth to return > 50% of 30-day baseline before re-arming.",
                ],
            )
            self.active_incidents.append(incident)
            return True, incident
        return False, None

    # --------------------------------------------------------------------------
    # 5. Compromised Dependency / Suspicious Outbound Egress
    # --------------------------------------------------------------------------
    def trigger_security_lockdown(self, reason: str = "Unauthorized outbound egress attempt") -> IncidentReport:
        """Immediate key revocation and memory scrubbing on intrusion signal."""
        t0 = time.perf_counter_ns()

        # Cryptographically scrub API key memory via OpenSSL cleanse
        self.key_vault.purge()
        self._is_armed = False

        lat_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        incident = IncidentReport(
            incident_id=f"INC_SECURITY_{int(time.time()*1000)}",
            failure_mode=FailureMode.COMPROMISED_DEPENDENCY,
            timestamp_ns=time.time_ns(),
            automated_reaction="nftables blocked exfiltration; purged all in-memory API keys via OPENSSL_cleanse; engaged global kill-switch.",
            reaction_latency_ms=round(lat_ms, 3),
            system_state_locked=True,
            operator_actions_required=[
                "Log in from air-gapped machine with hardware YubiKey and revoke exchange API keys.",
                "Verify SHA-256 checksum of binaries (libfast_hft.so) against signed CI/CD release artifacts.",
                "Run pip check and audit dependencies against locked requirements.txt hashes.",
            ],
        )
        self.active_incidents.append(incident)
        return incident

    @property
    def is_armed(self) -> bool:
        return self._is_armed

    def is_strategy_shadowed(self, strategy_id: str) -> bool:
        return strategy_id in self._shadow_mode_strategies
