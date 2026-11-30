#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT ENGINE — AUTOMATED WATCHDOG CONTROLLER & DAEMON LAUNCHER
# ==============================================================================
# Usage:
#   ./scripts/watchdog.sh start       # Starts watchdog in background
#   ./scripts/watchdog.sh stop        # Stops background watchdog
#   ./scripts/watchdog.sh status      # Checks watchdog liveness and status
#   ./scripts/watchdog.sh check       # Runs single audit check now
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PID_FILE="${ROOT_DIR}/tango/watchdog.pid"
PORT="${2:-8000}"

PY_BIN="${ROOT_DIR}/.venv/bin/python"
if [ ! -f "${PY_BIN}" ]; then
    PY_BIN="python3"
fi

COMMAND="${1:-status}"

case "${COMMAND}" in
    start)
        if [ -f "${PID_FILE}" ] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
            echo "[OK] Watchdog is already running (PID: $(cat "${PID_FILE}"))."
            exit 0
        fi
        echo "=================================================================="
        echo "   LAUNCHING TANGO AUTOMATED WATCHDOG & SELF-HEALING SUPERVISOR   "
        echo "=================================================================="
        nohup "${PY_BIN}" "${ROOT_DIR}/scripts/watchdog.py" --port "${PORT}" --interval 3.0 > "${ROOT_DIR}/tango/watchdog.out" 2>&1 &
        echo $! > "${PID_FILE}"
        echo "[SUCCESS] Watchdog daemon started in background with PID: $(cat "${PID_FILE}")"
        ;;

    stop)
        if [ -f "${PID_FILE}" ]; then
            PID="$(cat "${PID_FILE}")"
            if kill -0 "${PID}" 2>/dev/null; then
                kill "${PID}" 2>/dev/null || true
                rm -f "${PID_FILE}"
                echo "[SUCCESS] Stopped Watchdog daemon (PID: ${PID})."
            else
                echo "[INFO] Watchdog PID file existed but process was not active. Cleaned up."
                rm -f "${PID_FILE}"
            fi
        else
            echo "[INFO] Watchdog is not currently running."
        fi
        ;;

    check)
        "${PY_BIN}" "${ROOT_DIR}/scripts/watchdog.py" --port "${PORT}" --once
        ;;

    status)
        if [ -f "${PID_FILE}" ] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
            echo "[STATUS] Watchdog daemon is ACTIVE (PID: $(cat "${PID_FILE}"))."
            if [ -f "${ROOT_DIR}/tango/watchdog_state.json" ]; then
                cat "${ROOT_DIR}/tango/watchdog_state.json"
            fi
        else
            echo "[STATUS] Watchdog daemon is NOT running in background."
            echo "Running one-time health check:"
            "${PY_BIN}" "${ROOT_DIR}/scripts/watchdog.py" --port "${PORT}" --once
        fi
        ;;

    *)
        echo "Usage: $0 {start|stop|status|check} [port]"
        exit 1
        ;;
esac
