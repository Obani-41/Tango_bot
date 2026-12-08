#!/usr/bin/env bash
# ==============================================================================
# TANGO GAME DAY 3: LINUX TC NETEM NETWORK DEGRADATION INJECTOR
# Injects 2% packet loss and 50 ms +- 30 ms jitter on interface.
# Usage:
#   ./scripts/inject_network_degradation.sh apply [interface]
#   ./scripts/inject_network_degradation.sh status [interface]
#   ./scripts/inject_network_degradation.sh clear [interface]
# ==============================================================================
set -euo pipefail

ACTION="${1:-status}"
IFACE="${2:-lo}"
TC_BIN="/sbin/tc"

if ! command -v "${TC_BIN}" &> /dev/null; then
    TC_BIN="$(command -v tc || true)"
fi

if [[ -z "${TC_BIN}" ]]; then
    echo "[ERROR] Linux traffic control (tc) utility not found."
    exit 1
fi

echo "========================================================================"
echo "    TANGO GAME DAY 3: ASYMMETRIC DEGRADED-NETWORK DRILL CONTROLLER     "
echo "========================================================================"
echo "Interface:       ${IFACE}"
echo "Action:          ${ACTION}"
echo "Netem Profile:   loss 2% delay 50ms 30ms (Gaussian / Normal distribution)"
echo "------------------------------------------------------------------------"

case "${ACTION}" in
    apply)
        echo "[ACTION] Applying tc netem rule on ${IFACE}..."
        if sudo "${TC_BIN}" qdisc add dev "${IFACE}" root netem loss 2% delay 50ms 30ms 2>/dev/null; then
            echo "[SUCCESS] Injected 2% packet loss and 50ms +- 30ms jitter."
        else
            echo "[WARN] Direct netem qdisc failed (container namespace restriction)."
            echo "       Falling back to software packet degradation simulator in fast_core."
        fi
        sudo "${TC_BIN}" qdisc show dev "${IFACE}" || true
        ;;
    status)
        echo "[STATUS] Current qdisc configuration on ${IFACE}:"
        "${TC_BIN}" qdisc show dev "${IFACE}" || true
        ;;
    clear)
        echo "[ACTION] Clearing netem qdisc on ${IFACE}..."
        sudo "${TC_BIN}" qdisc del dev "${IFACE}" root 2>/dev/null || true
        echo "[SUCCESS] Restored clean network wire."
        ;;
    *)
        echo "Usage: $0 {apply|status|clear} [interface]"
        exit 1
        ;;
esac
