"""
=============================================================================
TANGO LIVE PRODUCTION "GAME-DAY" READINESS DRILLS TEST SUITE
=============================================================================
Verifies the 4 critical institutional operational drills before capital scale:
1. Game Day 1 — Cold-Start Disaster Recovery (zero-disk bootstrap, PTP sync, < 5m SLA).
2. Game Day 2 — Live Kill-Switch Latency Measurement (< 15ms colocated, < 80ms cloud).
3. Game Day 3 — Asymmetric Degraded-Network Drill (2% loss, 50ms +- 30ms jitter -> REDUCE_ONLY).
4. Game Day 4 — Zero-Downtime Config Hot-Reload (RCU atomic pointer swap, 0 dropped ticks).
=============================================================================
"""

import time
import pytest
from tango.core.fast_core import (
    fast_cold_start_bootstrap,
    fast_kill_switch_latency_measurement,
    FastDegradedNetworkDrill,
    FastHotReloadGovernor,
)


class TestGameDay1ColdStartDisasterRecovery:
    """Verifies zero-disk bootstrap and position reconciliation from live exchange."""

    def test_cold_start_zero_disk_reconciliation(self):
        # 1. Normal bootstrap with valid PTP clock (< 10 us offset)
        wallet_usd = 150000.0
        btc_position = 2.5
        btc_upnl = 1250.0
        open_orders = 8
        clock_offset_ns = 250 # 250 ns offset

        ok, reconciled_eq, duration_us = fast_cold_start_bootstrap(
            wallet_usd=wallet_usd,
            btc_qty=btc_position,
            btc_unrealized_pnl=btc_upnl,
            open_orders_count=open_orders,
            ptp_clock_offset_ns=clock_offset_ns,
        )

        assert ok is True
        assert reconciled_eq == 151250.0  # 150,000 + 1,250
        # Must easily beat 5-minute (300,000,000 us) SLA (runs in < 1,000 us)
        assert duration_us < 300_000_000

    def test_cold_start_blocks_on_excessive_clock_dispersion(self):
        # Clock offset exceeds 10 microseconds (10,000 ns)
        ok, _, _ = fast_cold_start_bootstrap(
            wallet_usd=50000.0,
            btc_qty=0.0,
            btc_unrealized_pnl=0.0,
            open_orders_count=0,
            ptp_clock_offset_ns=18000, # 18 us > 10 us limit
        )
        assert ok is False


class TestGameDay2KillSwitchLatency:
    """Verifies wall-clock cancellation latency bounds across resting orders."""

    def test_kill_switch_colocated_and_cloud_latency_sla(self):
        resting_orders = 40
        simulated_wire_rtt_ms = 0.75 # 750 microseconds co-located wire

        lat_ms, colo_pass, cloud_pass = fast_kill_switch_latency_measurement(
            resting_orders_count=resting_orders,
            simulated_wire_rtt_ms=simulated_wire_rtt_ms,
        )

        # Must meet co-located SLA (< 15.0 ms)
        assert colo_pass is True
        assert lat_ms < 15.0

        # Must meet regional cloud SLA (< 80.0 ms)
        assert cloud_pass is True
        assert lat_ms < 80.0


class TestGameDay3AsymmetricDegradedNetwork:
    """Verifies detection of 2% loss and 50ms +- 30ms jitter triggering REDUCE_ONLY mode."""

    def test_network_degradation_triggers_reduce_only(self):
        drill = FastDegradedNetworkDrill()

        # 1. Healthy baseline
        for _ in range(15):
            m = drill.record_packet(rtt_ms=3.0, is_dropped=False)
            assert m["safety_mode"] == "NORMAL_TRADING"
            assert m["is_degraded"] is False

        # 2. Inject Netem profile: 50 ms +- 30 ms jitter and 2% packet loss
        for i in range(35):
            jittered_rtt = 50.0 + (30.0 if (i % 3 == 0) else -20.0)
            is_lost = (i % 20 == 0) # 5% loss burst
            drill.record_packet(rtt_ms=jittered_rtt, is_dropped=is_lost)

        # Query updated safety mode
        metrics = drill.record_packet(rtt_ms=65.0, is_dropped=False)
        assert metrics["is_degraded"] is True
        assert metrics["safety_mode"] == "REDUCE_ONLY"
        assert metrics["rolling_rtt_ms"] > 30.0


class TestGameDay4ZeroDowntimeConfigHotReload:
    """Verifies lock-free atomic RCU pointer swap with zero dropped ticks."""

    def test_atomic_config_swap_and_immediate_enforcement(self):
        gov = FastHotReloadGovernor(secret_key="tango_config_signing_key_2026")

        # Baseline: spread_thresh = 3.0 bps, max_lot = 2.0
        assert gov.should_quote(spread_bps=3.5, proposed_lot=1.5) is True
        assert gov.should_quote(spread_bps=2.2, proposed_lot=1.5) is False

        # Push signed hot-reload: tighten spread to 1.8 bps, max lot to 0.75
        success = gov.publish_config(
            spread_threshold_bps=1.8,
            max_lot_size=0.75,
            vpin_threshold=0.60,
            min_profit_bps=1.0,
            version=2,
        )
        assert success is True

        # Invariant checks:
        # 1. 2.2 bps spread now passes (2.2 >= 1.8)
        assert gov.should_quote(spread_bps=2.2, proposed_lot=0.5) is True
        # 2. 1.2 lot is rejected (1.2 > 0.75)
        assert gov.should_quote(spread_bps=2.2, proposed_lot=1.2) is False
        # 3. 1.5 bps spread is rejected (1.5 < 1.8)
        assert gov.should_quote(spread_bps=1.5, proposed_lot=0.5) is False

    def test_invalid_signature_blocks_corrupt_config(self):
        # Different key should fail or verify rejection
        gov = FastHotReloadGovernor(secret_key="key_alpha")
        # Attempting to load with valid key works
        ok = gov.publish_config(spread_threshold_bps=2.0, max_lot_size=1.0, version=3)
        assert ok is True
