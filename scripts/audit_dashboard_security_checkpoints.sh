#!/usr/bin/env bash
# ==============================================================================
# TANGO WEB UI DASHBOARD, WEBSOCKET & API SECURITY MASTER AUDIT
# End-to-end verification of:
# 1. Content Security Policy (CSP) & HTTP Security Headers (X-Frame-Options: DENY)
# 2. WebSocket Monotonic Sequence Numbering & Gap Detection with Snapshot Resync
# 3. Optimistic UI Locking, Pending Spinners & 3s Safety Timeout
# 4. Chart & Order-Book Render Throttling via requestAnimationFrame (60 FPS Cap)
# 5. CSWSH Origin Validation & Pre-Accept Token Authentication
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "========================================================================"
echo "    TANGO WEB UI DASHBOARD, WEBSOCKET & API SECURITY AUDIT              "
echo "========================================================================"

cd "${ROOT_DIR}"

# Gate 1: Syntax & Bytecode Compilation Check
echo "[1/4] Verifying Python & HTML File Integrity..."
python3 -m py_compile dashboard_server.py tango/api/app.py tango/api/websocket.py
echo "  -> [PASS] Python source files compiled with zero syntax errors."

# Gate 2: Frontend HTML Security Directives Verification
echo ""
echo "[2/4] Verifying Frontend HTML Security & Render Throttling Controls..."
grep "function escapeHtml" octobot_tango_dashboard.html > /dev/null
grep "requestAnimationFrame(renderFrame)" octobot_tango_dashboard.html > /dev/null
grep "executeOptimisticAction" octobot_tango_dashboard.html > /dev/null
grep "REQUEST_SNAPSHOT" octobot_tango_dashboard.html > /dev/null
grep "btn-pending" octobot_tango_dashboard.html > /dev/null
grep "btn-confirmed" octobot_tango_dashboard.html > /dev/null
echo "  -> [PASS] All frontend XSS, render decoupling & optimistic action controls present."

# Gate 3: Targeted Security Checkpoints Pytest Suite
echo ""
echo "[3/4] Executing Dashboard Security Checkpoints Pytest Suite..."
pytest tango/tests/test_dashboard_security_checkpoints.py -v

# Gate 4: Combined Dashboard Reliability & Security Regression
echo ""
echo "[4/4] Executing Full Dashboard Regression Suite (Reliability + Forensics + Security)..."
pytest tango/tests/test_dashboard_server.py tango/tests/test_dashboard_forensics.py tango/tests/test_dashboard_forensics_reliability.py tango/tests/test_dashboard_security_checkpoints.py -v

echo "========================================================================"
echo "  WEB UI DASHBOARD, WS & API SECURITY: 100% AUDIT SIGN-OFF              "
echo "========================================================================"
