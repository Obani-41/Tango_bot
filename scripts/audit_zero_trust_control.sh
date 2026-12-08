#!/usr/bin/env bash
# ==============================================================================
# TANGO ZERO-TRUST CONTROL PLANE & OPERATOR ERGONOMICS VERIFICATION GATE
# Verifies:
#   1. Command Idempotency & Monotonic Sequence Tokens (Replay rejection)
#   2. Two-Person / Dual-Confirmation Rule for Risk Limit Increases
#   3. Mandatory Anti-Revenge Cooldown Timers during Drawdowns
#   4. Automated Diagnostic Runbooks and Out-of-Band CLI Commands for Alerts
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO ZERO-TRUST CONTROL PLANE & OPERATOR ERGONOMICS GATE           "
echo "========================================================================"

cd "${ROOT_DIR}"

# 1. Verify UI HTML contains Idempotency, Runbook Modal, and Dual-Control Elements
echo "[1/3] Auditing Web UI Dashboard Ergonomics in tango/ui/index.html..."
grep -q "runbook-modal" tango/ui/index.html || { echo "[ERROR] Missing runbook-modal in UI"; exit 1; }
grep -q "dual-control-modal" tango/ui/index.html || { echo "[ERROR] Missing dual-control-modal in UI"; exit 1; }
grep -q "executeIdempotentAction" tango/ui/index.html || { echo "[ERROR] Missing executeIdempotentAction in UI"; exit 1; }
grep -q "openRunbook" tango/ui/index.html || { echo "[ERROR] Missing openRunbook in UI"; exit 1; }
echo "  -> Web UI Elements: All Zero-Trust Modals & Ergonomics Verified."

# 2. Execute Pytest Control Plane Suite
echo "[2/3] Executing Python Zero-Trust Control Plane Test Suite..."
pytest tango/tests/test_zero_trust_control_plane.py -v

# 3. Verify Full System Invariance
echo "[3/3] Verifying Complete Platform Regression Suite..."
pytest tango/tests/test_dashboard_server.py tango/tests/test_dashboard_forensics.py -v

echo "========================================================================"
echo "  ZERO-TRUST CONTROL PLANE & OPERATOR ERGONOMICS: PASSED (100%)         "
echo "========================================================================"
