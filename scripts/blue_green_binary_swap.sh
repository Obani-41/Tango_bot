#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO ZERO-DOWNTIME BLUE/GREEN BINARY SWAP PROTOCOL VERIFICATION    "
echo "========================================================================"
echo "Target SLA: Quoting Interruption < 500.0 ms (Shadow L2 Order Book Parity)"
echo ""

cd "${ROOT_DIR}"

python3 -c "
import sys
import time
from tango.pipeline.blue_green_cutover import blue_green_coordinator, InstanceState

print('[PHASE 1] Pre-Flight Inspection of Active Instance A (Blue)...')
state = blue_green_coordinator.get_state()
inst_a = state['instance_a']
print(f'  -> Instance A: {inst_a[\"instance_id\"]} ({inst_a[\"version\"]}) | State: {inst_a[\"state\"]}')
assert inst_a['state'] == 'PRIMARY_ACTIVE', 'Instance A must be PRIMARY_ACTIVE'
print('  -> [PASS] Instance A actively quoting and healthy.')

print('\n[PHASE 2 & 3] Spawning Instance B (Green) in SHADOW_READ_ONLY Mode & Syncing L2 Books...')
# Executing cutover coordinator
report = blue_green_coordinator.execute_cutover(new_version='v2.5.0-native-opt', new_binary_path='/home/user/tango/bin/tango_engine_v250')

print(f'  -> Spawned Instance B: {report.new_instance_id} ({report.new_version})')
print(f'  -> Phase 2 Shadow Spawn: {\"PASS\" if report.phase2_shadow_spawn_pass else \"FAIL\"}')
print(f'  -> Phase 3 L2 Book Sync: {\"PASS\" if report.phase3_book_sync_pass else \"FAIL\"}')
assert report.phase2_shadow_spawn_pass and report.phase3_book_sync_pass

print('\n[PHASE 4] Verifying Zero State Drift Between Blue & Green...')
print(f'  -> Phase 4 State Drift Check: {\"PASS (Zero Drift Verified)\" if report.phase4_drift_zero_pass else \"FAIL\"}')
assert report.phase4_drift_zero_pass

print('\n[PHASE 5] Executing Atomic Quoting Drain & Promotion...')
print(f'  -> Instance A Resting Orders Drained in: {report.phase5_drain_duration_ms:.2f} ms')
print(f'  -> Total Quoting Interruption Latency:  {report.total_interruption_ms:.2f} ms')
print(f'  -> Quoting SLA Target:                 < {report.sla_threshold_ms:.1f} ms')

if report.sla_met:
    print(f'  -> [PASS] ZERO-DOWNTIME CUTOVER MET SLA ({report.total_interruption_ms:.2f} ms < {report.sla_threshold_ms:.1f} ms).')
else:
    print(f'  -> [FAIL] Quoting SLA breached!')
    sys.exit(1)

print('\n========================================================================')
print('  BLUE/GREEN CUTOVER COMPLETE: GREEN IS NOW PRIMARY ACTIVE QUOTER       ')
print('========================================================================')
"

echo "[SUCCESS] Blue/Green zero-downtime swap protocol fully verified."
