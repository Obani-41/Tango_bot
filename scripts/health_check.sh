#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT ENGINE — AUTOMATED HEALTH & INTEGRITY DIAGNOSTIC PROBE
# ==============================================================================
# Exit codes:
#   0 = HEALTHY (All checks passed, zero errors)
#   1 = WARNING / DEGRADED (Non-fatal warning, maintenance recommended)
#   2 = CRITICAL / DEAD (Server unresponsive, immediate restart required)
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${ROOT_DIR}/tango/tango_store.db"
WAL_PATH="${DB_PATH}-wal"
SERVER_PORT="${1:-8000}"
HOST="${2:-127.0.0.1}"

TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
ERRORS=0
WARNINGS=0
DETAILS=()

# 1. Native C++ Binary Check
CPP_SO="${ROOT_DIR}/tango/cpp/libfast_hft.so"
CORE_SO="${ROOT_DIR}/tango/core/fast_hft.so"
if [ ! -f "${CPP_SO}" ] || [ ! -f "${CORE_SO}" ]; then
    WARNINGS=$((WARNINGS + 1))
    DETAILS+=("C++ native shared objects missing or need rebuild")
fi

# 2. Database Integrity Check
if [ -f "${DB_PATH}" ]; then
    DB_CHECK=$(python3 -c "import sqlite3; conn = sqlite3.connect('${DB_PATH}'); print(conn.execute('PRAGMA quick_check;').fetchone()[0])" 2>/dev/null || echo "FAILED")
    if [ "${DB_CHECK}" != "ok" ]; then
        ERRORS=$((ERRORS + 1))
        DETAILS+=("SQLite quick_check failed: ${DB_CHECK}")
    fi
    # Check WAL size
    if [ -f "${WAL_PATH}" ]; then
        WAL_SIZE_KB=$(du -k "${WAL_PATH}" | cut -f1)
        if [ "${WAL_SIZE_KB}" -gt 102400 ]; then
            WARNINGS=$((WARNINGS + 1))
            DETAILS+=("WAL file elevated (${WAL_SIZE_KB} KB) - checkpoint recommended (>100MB)")
        fi
    fi
else
    WARNINGS=$((WARNINGS + 1))
    DETAILS+=("SQLite database not found at ${DB_PATH}")
fi

# 3. HTTP Telemetry Endpoint Liveness Check
HTTP_RESP=$(curl -s -m 2 "http://${HOST}:${SERVER_PORT}/api/v1/system/telemetry" 2>/dev/null || echo "TIMEOUT")
if [ "${HTTP_RESP}" = "TIMEOUT" ] || [ -z "${HTTP_RESP}" ]; then
    ERRORS=$((ERRORS + 1))
    DETAILS+=("HTTP API unresponsive on http://${HOST}:${SERVER_PORT}")
else
    # Parse status from JSON
    STATUS=$(echo "${HTTP_RESP}" | grep -o '"status":"[^"]*"' | cut -d'"' -f4)
    if [ "${STATUS}" != "HEALTHY" ]; then
        WARNINGS=$((WARNINGS + 1))
        DETAILS+=("API reported non-healthy status: ${STATUS}")
    fi
    # Check active strategies
    ACTIVE_STRATS=$(echo "${HTTP_RESP}" | grep -o '"active_strategies":[0-9]*' | cut -d':' -f2)
    if [ -n "${ACTIVE_STRATS}" ] && [ "${ACTIVE_STRATS}" -eq 0 ]; then
        WARNINGS=$((WARNINGS + 1))
        DETAILS+=("Zero active trading strategies running")
    fi
fi

# 4. Memory & Process Inspection
SERVER_PID=$(lsof -ti :${SERVER_PORT} 2>/dev/null || ss -tulpn "sport = :${SERVER_PORT}" 2>/dev/null | grep -o "pid=[0-9]*" | head -n1 | cut -d'=' -f2)
MEM_MB=0
if [ -n "${SERVER_PID}" ]; then
    MEM_KB=$(ps -p "${SERVER_PID}" -o rss= 2>/dev/null || echo "0")
    MEM_MB=$((MEM_KB / 1024))
    if [ "${MEM_MB}" -gt 500 ]; then
        WARNINGS=$((WARNINGS + 1))
        DETAILS+=("Process memory elevated: ${MEM_MB} MB (limit: 500 MB)")
    fi
else
    if [ "${ERRORS}" -gt 0 ]; then
        DETAILS+=("No server process bound to port ${SERVER_PORT}")
    fi
fi

# Determine Overall Health Status
if [ "${ERRORS}" -gt 0 ]; then
    OVERALL_STATUS="CRITICAL"
    EXIT_CODE=2
elif [ "${WARNINGS}" -gt 0 ]; then
    OVERALL_STATUS="DEGRADED"
    EXIT_CODE=1
else
    OVERALL_STATUS="HEALTHY"
    EXIT_CODE=0
fi

# Join details into formatted string
DETAILS_STR=$(IFS="; "; echo "${DETAILS[*]}")
if [ -z "${DETAILS_STR}" ]; then
    DETAILS_STR="All automated health checks passed cleanly"
fi

# Output JSON
cat <<EOF
{
  "timestamp": "${TIMESTAMP}",
  "status": "${OVERALL_STATUS}",
  "exit_code": ${EXIT_CODE},
  "errors_count": ${ERRORS},
  "warnings_count": ${WARNINGS},
  "port": ${SERVER_PORT},
  "pid": "${SERVER_PID}",
  "memory_mb": ${MEM_MB},
  "details": "${DETAILS_STR}"
}
EOF

exit ${EXIT_CODE}
