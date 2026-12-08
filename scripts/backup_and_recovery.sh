#!/usr/bin/env bash
# ==============================================================================
# TANGO ATOMIC STATE BACKUP & DISASTER RECOVERY
# ==============================================================================
set -euo pipefail

BACKUP_ROOT="/home/user/backups"
TIMESTAMP=$(date +'%Y%m%d_%H%M%S')
BACKUP_DIR="${BACKUP_ROOT}/${TIMESTAMP}"
mkdir -p "$BACKUP_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
NC='\033[0m'

echo -e "${CYAN}[INFO] Initiating atomic SQLite checkpoint...${NC}"
if [ -f "/home/user/tango.db" ]; then
    sqlite3 /home/user/tango.db "PRAGMA wal_checkpoint(TRUNCATE);" || true
    cp /home/user/tango.db "$BACKUP_DIR/tango.db"
    echo -e "${GREEN}[OK] SQLite database snapshotted.${NC}"
fi

echo -e "${CYAN}[INFO] Copying strategy and risk configuration files...${NC}"
mkdir -p "$BACKUP_DIR/data"
cp -r /home/user/tango/data/*.json "$BACKUP_DIR/data/" 2>/dev/null || true

echo -e "${CYAN}[INFO] Compressing snapshot archive...${NC}"
ARCHIVE_PATH="${BACKUP_ROOT}/tango_backup_${TIMESTAMP}.tar.gz"
tar -czf "$ARCHIVE_PATH" -C "$BACKUP_DIR" .
rm -rf "$BACKUP_DIR"

echo -e "${GREEN}[OK] Backup archive created successfully at: ${ARCHIVE_PATH}${NC}"

# Retention: prune backups older than 7 days
find "$BACKUP_ROOT" -name "tango_backup_*.tar.gz" -type f -mtime +7 -delete 2>/dev/null || true
echo -e "${CYAN}[INFO] Backup retention check complete.${NC}"
