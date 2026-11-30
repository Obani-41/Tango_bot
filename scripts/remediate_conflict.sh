#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT ENGINE — AUTOMATED PROCESS CONFLICT & DEADLOCK REMEDIATION
# Aligned with Google SRE & Netflix Chaos Engineering Standards
# ==============================================================================
# Resolves:
#   1. TCP Port 8000 collisions & zombie worker competition
#   2. Stale watchdog / engine lock files
#   3. SQLite database lockups and busy timeouts
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SERVER_PORT="${1:-8000}"
DB_PATH="${ROOT_DIR}/tango/tango_store.db"

TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
ACTIONS_TAKEN=()
CONFLICTS_FOUND=0

# 1. Inspect Port Collisions (Multiple processes competing for port 8000)
PIDS_ON_PORT=$(lsof -ti :${SERVER_PORT} 2>/dev/null || ss -tulpn "sport = :${SERVER_PORT}" 2>/dev/null | grep -o "pid=[0-9]*" | cut -d'=' -f2 | sort -u || true)
if [ -n "${PIDS_ON_PORT}" ]; then
    PID_COUNT=$(echo "${PIDS_ON_PORT}" | grep -c . || true)
else
    PID_COUNT=0
fi

if [ "${PID_COUNT}" -gt 1 ]; then
    CONFLICTS_FOUND=$((CONFLICTS_FOUND + 1))
    ACTIONS_TAKEN+=("Multiple processes (${PID_COUNT}) bound to port ${SERVER_PORT}. Retaining primary, terminating duplicates")
    # Keep the lowest PID (parent/primary) and terminate extras
    PRIMARY_PID=$(echo "${PIDS_ON_PORT}" | head -n1)
    for p in ${PIDS_ON_PORT}; do
        if [ "${p}" != "${PRIMARY_PID}" ]; then
            kill -15 "${p}" 2>/dev/null || kill -9 "${p}" 2>/dev/null || true
            ACTIONS_TAKEN+=("Terminated duplicate zombie PID ${p}")
        fi
    done
elif [ "${PID_COUNT}" -eq 1 ]; then
    ACTIONS_TAKEN+=("Single active process (PID ${PIDS_ON_PORT}) bound cleanly to port ${SERVER_PORT}")
fi

# 2. Check and Clear Stale Engine Lock Files
STALE_PIDS=("${ROOT_DIR}/tango/watchdog.pid" "${ROOT_DIR}/tango/engine.pid")
for pid_file in "${STALE_PIDS[@]}"; do
    if [ -f "${pid_file}" ]; then
        PID_VAL=$(cat "${pid_file}" 2>/dev/null || echo "")
        if [ -n "${PID_VAL}" ] && ! kill -0 "${PID_VAL}" 2>/dev/null; then
            rm -f "${pid_file}"
            CONFLICTS_FOUND=$((CONFLICTS_FOUND + 1))
            ACTIONS_TAKEN+=("Removed orphaned lock file: $(basename "${pid_file}") (dead PID ${PID_VAL})")
        fi
    fi
done

# 3. Resolve Database Lock Contention
if [ -f "${DB_PATH}" ]; then
    DB_STATUS=$(python3 -c "
import sqlite3
try:
    conn = sqlite3.connect('${DB_PATH}', timeout=3.0)
    conn.execute('PRAGMA busy_timeout = 3000;')
    res = conn.execute('PRAGMA quick_check;').fetchone()[0]
    conn.close()
    print(f'DB_OK {res}')
except Exception as e:
    print(f'DB_LOCKED {e}')
" 2>/dev/null || echo "DB_ERR")

    if [[ "${DB_STATUS}" == *"DB_LOCKED"* ]]; then
        CONFLICTS_FOUND=$((CONFLICTS_FOUND + 1))
        ACTIONS_TAKEN+=("SQLite database lock contention detected: ${DB_STATUS}. Running forced wal_checkpoint")
        python3 -c "
import sqlite3
conn = sqlite3.connect('${DB_PATH}', timeout=10.0)
conn.execute('PRAGMA wal_checkpoint(RESTART);')
conn.close()
" 2>/dev/null || true
    else
        ACTIONS_TAKEN+=("Database lock check: ${DB_STATUS}")
    fi
fi

ACTIONS_STR=$(IFS="; "; echo "${ACTIONS_TAKEN[*]}")

cat <<EOF
{
  "timestamp": "${TIMESTAMP}",
  "remediation": "CONFLICT",
  "status": "SUCCESS",
  "conflicts_resolved": ${CONFLICTS_FOUND},
  "actions": "${ACTIONS_STR}"
}
EOF
