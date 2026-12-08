# Tango HFT: Production Operations Runbook

---

## 1. System Overview & Operational States

The Tango HFT engine operates under four primary lifecycle states:
1. **WARMUP / INITIALIZING**: Hardware counters calibrated, database WAL verified, C++ shared libraries loaded, exchange connections established.
2. **ACTIVE / TRADING**: Market feeds subscribed, order book snapshots synchronized, quantitative strategies actively evaluating quotes, risk filters operational.
3. **SOFT HALT**: New order submissions paused; existing working orders maintained or passively cancelled; positions held.
4. **EMERGENCY STOP (PANIC)**: All open orders across all venues immediately cancelled; open positions closed or hedged via IOC market orders; engine state flushed to disk and locked.

---

## 2. Standard Operating Procedures (SOPs)

### 2.1 Starting the System
```bash
# Production Systemd Mode (Recommended)
sudo systemctl start tango

# Verify active status
sudo systemctl status tango

# Direct CLI Mode (For debugging or manual runs)
./scripts/start_prod.sh 0.0.0.0 8000
```

### 2.2 Stopping the System Cleanly
```bash
# Graceful shutdown (cancels active quotes, checkpoints WAL, flushes logs)
sudo systemctl stop tango
```

### 2.3 Restarting the Engine
```bash
sudo systemctl restart tango
```

---

## 3. Real-Time Health & Diagnostic Telemetry

### 3.1 Automated Health Check
Run the automated diagnostic check script to inspect memory, disk, network latency, and process liveness:
```bash
./scripts/health_check.sh
```

### 3.2 Real-Time Log Monitoring
```bash
# Stream engine operational events
tail -f tango/logs/engine.log

# Stream structured JSONL events (for indexing / parsing)
tail -f tango/logs/structured_events.jsonl | jq .

# Watchdog supervisor logs
tail -f tango/logs/watchdog.log
```

### 3.3 Dashboard Status Verification
Open your browser to:
`http://<YOUR_SERVER_IP>:8000`
Inspect:
- **WebSocket Latency**: Target $< 5.0$ ms.
- **Engine State**: Should display `ACTIVE`.
- **Ledger Invariant**: Conservation Delta must equal `0.00000000`.
- **System Memory**: Resident memory must stay below 2,000 MB on a 4GB instance.

---

## 4. Emergency Procedures & Incident Response

### 4.1 Triggering an Emergency Halt (Panic Button)
If abnormal market behavior, exchange API disconnects, or unexpected fills occur:

**Via the Web UI Dashboard:**
Click the red **EMERGENCY HALT** button in the upper right corner. This fires a signed POST request to `/api/v1/action/halt`.

**Via CLI:**
```bash
curl -X POST http://localhost:8000/api/v1/action/halt \
     -H "Authorization: Bearer <TANGO_AUTH_TOKEN>" \
     -H "Content-Type: application/json"
```

**Via Watchdog Signal:**
```bash
pkill -USR1 -f "tango/main.py"
```

### 4.2 Clearing Stale Locks & Re-enabling Trading
Once the root cause is resolved:
1. Verify position balances with exchanges directly.
2. Clear the panic flag:
   ```bash
   curl -X POST http://localhost:8000/api/v1/action/resume \
        -H "Authorization: Bearer <TANGO_AUTH_TOKEN>"
   ```
3. Restart the service if necessary:
   ```bash
   sudo systemctl restart tango
   ```

---

## 5. Memory & Performance Remediation

### 5.1 Memory Pressure on 4GB Instance
If system memory exceeds 80% utilization:
```bash
# Execute automated memory remediation
sudo ./scripts/remediate_memory.sh

# Force SQLite WAL truncation and page cache release
python3 -c "from tango.storage.db import checkpoint_wal; checkpoint_wal()"
```

### 5.2 Network Jitter or Socket Hang
If exchange WebSocket drops or ping exceeds 250ms:
```bash
sudo ./scripts/remediate_network.sh
```

---

## 6. Blue/Green Zero-Downtime Hot Swaps

To upgrade the native C++ engine without terminating the trading process or dropping market state:
1. Recompile the target shared library under a new version tag.
2. Run the automated swap script:
   ```bash
   ./scripts/blue_green_binary_swap.sh
   ```
3. The script compiles the new shared object, verifies symbol exports and signature validity, and swaps the symlink atomically (`ln -sfn`).

---

## 7. Database Backup, Recovery & Compaction

### 7.1 Automated Backup Creation
```bash
./scripts/backup_and_recovery.sh
```
This generates a timestamped, gzip-compressed snapshot of `tango_store.db` in `backups/`.

### 7.2 WAL Compaction
Under heavy trading volume, SQLite WAL logs can grow. To compact:
```bash
python3 -c "
import sqlite3
conn = sqlite3.connect('tango/storage/tango_store.db')
conn.execute('PRAGMA wal_checkpoint(TRUNCATE);')
conn.execute('VACUUM;')
conn.close()
print('Database compacted successfully.')
"
```

### 7.3 Restoring from Backup
```bash
sudo systemctl stop tango
cp backups/tango_store_latest.db.gz /tmp/
gunzip /tmp/tango_store_latest.db.gz
mv /tmp/tango_store_latest.db tango/storage/tango_store.db
sudo systemctl start tango
```
