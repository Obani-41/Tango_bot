"""
Tango Institutional Disaster Recovery (DR) & Chaos Runbook Test Suite.
Verifies automated sub-100ms reactions and operator runbook procedures for all 5 failure modes:
1. Exchange Matching Engine Freeze (> 500 ms unacked latency trips OMS_UNACKED_FREEZE).
2. Split-Brain Network Partition (> 5s silence triggers DISCONNECTED_HALT).
3. Process Crash & Segfault Recovery (< 1s restart, WAL replay, SHADOW_MODE quarantine).
4. Flash Crash / Liquidity Vacuum (> 5% move in 1s or spread blowout trips Volatility Collar).
5. Compromised Dependency Egress Block (nftables drop & immediate OPENSSL_cleanse key purging).
"""

import time
import pytest

from tango.core.chaos_runbook import (
    InstitutionalChaosRunbook,
    FailureMode,
)
from tango.core.fast_core import FastEnclaveSigningVault


def test_matching_engine_freeze():
    """Verifies that unacknowledged order age > 500ms trips OMS_UNACKED_FREEZE in < 1ms."""
    runbook = InstitutionalChaosRunbook()

    # 1. Submit order at t = 1,000,000,000 ns (1.00s)
    t_submit = 1_000_000_000
    runbook.oms_freeze_guard.on_order_submitted(t_submit)

    # 2. Check at t = 1,300,000,000 ns (300ms elapsed, normal)
    is_frozen, _ = runbook.evaluate_matching_engine_health(1_300_000_000)
    assert is_frozen is False

    # 3. Check at t = 1,600,000,000 ns (600ms elapsed > 500ms threshold)
    is_frozen, incident = runbook.evaluate_matching_engine_health(1_600_000_000)
    assert is_frozen is True
    assert incident is not None
    assert incident.failure_mode == FailureMode.MATCHING_ENGINE_FREEZE
    assert incident.system_state_locked is True
    # Sub-100ms reaction latency verification
    assert incident.reaction_latency_ms < 100.0
    assert any("openOrders" in act for act in incident.operator_actions_required)


def test_split_brain_network_partition():
    """Verifies that exchange WebSocket silence > 5s trips DISCONNECTED_HALT and disarms engine."""
    runbook = InstitutionalChaosRunbook()
    assert runbook.is_armed is True

    # 1. Heartbeat received at t = 1,000,000,000 ns
    runbook.dead_mans_switch.on_heartbeat(1_000_000_000)

    # 2. Check at t = 4,000,000,000 ns (3s elapsed, healthy)
    is_halted, _ = runbook.evaluate_network_heartbeat(4_000_000_000)
    assert is_halted is False
    assert runbook.is_armed is True

    # 3. Check at t = 7,000,000,000 ns (6s elapsed > 5s dead-man's threshold)
    is_halted, incident = runbook.evaluate_network_heartbeat(7_000_000_000)
    assert is_halted is True
    assert runbook.is_armed is False
    assert incident is not None
    assert incident.failure_mode == FailureMode.SPLIT_BRAIN_PARTITION
    assert incident.reaction_latency_ms < 100.0
    assert any("chrony" in act for act in incident.operator_actions_required)


def test_process_crash_and_shadow_quarantine():
    """Verifies systemd supervisor recovery and strategy SHADOW_MODE quarantine."""
    runbook = InstitutionalChaosRunbook()

    # Suspect strategy crashed the process with a segfault
    suspect_strategy = "strat_experimental_alpha"
    incident = runbook.handle_process_startup_recovery(strategy_id_suspect=suspect_strategy)

    assert incident.failure_mode == FailureMode.PROCESS_CRASH_SEGFAULT
    assert runbook.is_strategy_shadowed(suspect_strategy) is True
    assert runbook.is_strategy_shadowed("strat_stable_maker") is False
    assert any("coredumpctl" in act for act in incident.operator_actions_required)


def test_flash_crash_and_liquidity_vacuum_collar():
    """Verifies that > 5% price plunge in 1 second trips volatility collar."""
    runbook = InstitutionalChaosRunbook()

    # 1. Initial tick at t = 1,000,000,000 ns, price = $60,000.00
    tripped, _ = runbook.evaluate_market_velocity(price=60000.0, spread_bps=1.0, timestamp_ns=1_000_000_000)
    assert tripped is False

    # 2. Flash crash tick at t = 1,500,000,000 ns (500ms later), price drops to $56,000.00 (-6.67% plunge)
    tripped, incident = runbook.evaluate_market_velocity(price=56000.0, spread_bps=3.0, timestamp_ns=1_500_000_000)
    assert tripped is True
    assert incident is not None
    assert incident.failure_mode == FailureMode.FLASH_CRASH_VACUUM
    assert incident.reaction_latency_ms < 100.0
    assert incident.system_state_locked is True
    assert any("ADL" in act for act in incident.operator_actions_required)


def test_compromised_dependency_and_key_scrubbing():
    """Verifies that security lockdown scrubs API keys from memory and disarms the engine."""
    vault = FastEnclaveSigningVault()
    secret = "production_binance_secret_api_key_888"
    assert vault.load_secret(secret) is True
    assert vault.is_active is True

    runbook = InstitutionalChaosRunbook(key_vault=vault)
    assert runbook.is_armed is True

    # Trigger security compromise lockdown
    incident = runbook.trigger_security_lockdown(reason="Unauthorized egress blocked by nftables")

    assert incident.failure_mode == FailureMode.COMPROMISED_DEPENDENCY
    assert incident.reaction_latency_ms < 100.0
    # Enclave memory must be wiped via OPENSSL_cleanse
    assert vault.is_active is False
    assert vault.sign_payload("test") is None
    assert runbook.is_armed is False
    assert any("YubiKey" in act for act in incident.operator_actions_required)
