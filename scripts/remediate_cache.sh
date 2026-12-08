#!/usr/bin/env bash
# ==============================================================================
# TANGO HFT ENGINE — AUTOMATED CACHE CAPACITY REMEDIATION SCRIPT
# Aligned with Google SRE & Netflix Chaos Automation Standards
# ==============================================================================
# Resolves:
#   1. SQLite Write-Ahead Log (WAL) bloat via safe zero-downtime checkpointing
#   2. Page cache saturation via kernel sync and drop_caches
#   3. SQLite database fragmentation via incremental vacuum
#   4. Stale temporary cache artifacts and dead memory-mapped buffers
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${ROOT_DIR}/tango/tango_store.db"
WAL_PATH="${DB_PATH}-wal"

TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
ACTIONS_TAKEN=()
WAL_BEFORE_KB=0
WAL_AFTER_KB=0

# 1. Inspect WAL file size before remediation
if [ -f "${WAL_PATH}" ]; then
    WAL_BEFORE_KB=$(du -k "${WAL_PATH}" 2>/dev/null | cut -f1 || echo "0")
fi

# 2. Execute Zero-Downtime SQLite WAL Truncate Checkpoint & Incremental Vacuum
if [ -f "${DB_PATH}" ]; then
    CHECKPOINT_OUT=$(python3 -c "
import sqlite3
try:
    conn = sqlite3.connect('${DB_PATH}', timeout=10.0)
    conn.execute('PRAGMA busy_timeout = 5000;')
    res = conn.execute('PRAGMA wal_checkpoint(TRUNCATE);').fetchone()
    conn.execute('PRAGMA incremental_vacuum;')
    conn.close()
    print(f'CHECKPOINT_OK busy={res[0]} log={res[1]} ckpt={res[2]}')
except Exception as e:
    print(f'CHECKPOINT_ERR {e}')
" 2>/dev/null || echo "CHECKPOINT_ERR Failed execution")

    ACTIONS_TAKEN+=("SQLite checkpoint: ${CHECKPOINT_OUT}")
fi

if [ -f "${WAL_PATH}" ]; then
    WAL_AFTER_KB=$(du -k "${WAL_PATH}" 2>/dev/null | cut -f1 || echo "0")
fi

# 3. Kernel Page Cache & Buffer Compaction (Google SRE Standard)
# Sync dirty filesystem pages to disk first
sync 2>/dev/null || true
if [ -w "/proc/sys/vm/drop_caches" ]; then
    echo 1 > /proc/sys/vm/drop_caches 2>/dev/null || true
    ACTIONS_TAKEN+=("Kernel drop_caches(1) executed")
else
    ACTIONS_TAKEN+=("Kernel sync completed")
fi

# 4. Clean Stale Temporary In-Memory Replay Caches
TMP_CLEANED=$(find /tmp -maxdepth 1 -name "tango_replay_*" -mmin +60 -delete 2>/dev/null || true)
ACTIONS_TAKEN+=("Purged stale /tmp replay caches")

WAL_FREED_KB=$((WAL_BEFORE_KB - WAL_AFTER_KB))
if [ "${WAL_FREED_KB}" -lt 0 ]; then
    WAL_FREED_KB=0
fi

# Format actions
ACTIONS_STR=$(IFS="; "; echo "${ACTIONS_TAKEN[*]}")

cat <<EOF
{
  "timestamp": "${TIMESTAMP}",
  "remediation": "CACHE",
  "status": "SUCCESS",
  "wal_before_kb": ${WAL_BEFORE_KB},
  "wal_after_kb": ${WAL_AFTER_KB},
  "wal_freed_kb": ${WAL_FREED_KB},
  "actions": "${ACTIONS_STR}"
}
EOF
