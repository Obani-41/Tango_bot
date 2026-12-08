# Institutional Disaster Recovery (DR) & Chaos Runbook

Tango quantitative infrastructure enforces strict automated tripwires for sudden exchange disconnections, kernel segfaults, matching engine freezes, flash crashes, and security compromises.

---

## 1. Failure Modes & Automated System Reaction Matrix

| Failure Mode | Automated System Reaction (`< 100 ms`) | Operator Runbook & Recovery Verification |
| :--- | :--- | :--- |
| **Exchange Matching Engine Freeze**<br>*(API accepts orders, zero execution reports)* | `PENDING_NEW` timeout (`> 500 ms`) trips `OMS_UNACKED_FREEZE`; blocks new orders; switches to secondary REST/WS query. | 1. Check exchange status page.<br>2. Query `/openOrders` via out-of-band CLI.<br>3. Manually flatten once matching resumes. |
| **Split-Brain Network Partition**<br>*(Bot loses exchange WS, still reaches UI)* | Exchange `cancelAllAfter` (`5 s`) sweeps resting quotes; C++ enters `DISCONNECTED_HALT`. | 1. Wait for `chrony` time sync.<br>2. Execute full L2 snapshot rebuild.<br>3. Verify position parity before toggling `ARMED`. |
| **Python 3.13 Crash / Segfault in C-Extension** | Supervisor (`systemd` with `StartLimitBurst`) restarts process in `< 1 s`; C++ startup reads WAL & reconciles live exchange state. | 1. Inspect core dump (`coredumpctl` / `gdb` backtrace).<br>2. Lock strategy in `SHADOW_MODE` until root cause patched. |
| **Flash Crash / Liquidity Vacuum**<br>*(`> 5%` move in `1 s`)* | Volatility collar (`±3σ`) + spread gate (`> max_spread_bps`) halt new entries; existing stops execute via collared IOC. | 1. Review markout curves and margin ratio.<br>2. Inspect for unhedged dust or ADL events before re-enabling. |
| **Compromised Dependency / Suspicious Outbound Traffic** | `nftables` drops unauthorized egress; hardware/API kill-switch revokes exchange API key via management endpoint. | 1. Rotate API keys immediately.<br>2. Verify binary SHA-256 checksum against signed CI build artifact. |

---

## 2. Technical Operational Procedures

### Incident 1: Exchange Matching Engine Freeze
1. **Diagnosis:** `OMS_UNACKED_FREEZE` alert fired on dashboard; unacknowledged order age $> 500\text{ ms}$.
2. **Immediate Action:** The bot has already blocked new order generation. Do not force new orders.
3. **Out-of-Band Audit Command:**
   ```bash
   python3 -c "from tango.core.chaos_runbook import InstitutionalChaosRunbook; print('OMS Health Check')"
   curl -s -X GET "https://api.binance.com/api/v3/openOrders" -H "X-MBX-APIKEY: <KEY>"
   ```
4. **Resolution:** If the matching engine is dropping reports, execute manual emergency flatten from the UI or command line once the exchange confirms order book processing is back online.

### Incident 2: Split-Brain Network Partition
1. **Diagnosis:** Web UI remains accessible over WireGuard, but exchange WebSocket latency exceeds 5 seconds.
2. **Automated Safety:** Binance/Bybit `cancelAllAfter: 5s` dead-man's switch server-side sweeps all resting limit quotes.
3. **Recovery Verification:**
   ```bash
   chronyc tracking
   # Verify system clock offset is < 10 microseconds
   ```
4. Rebuild the Level-2 order book depth from fresh REST snapshot before switching engine state back to `ARMED`.

### Incident 3: Python 3.13 Crash / Segfault Recovery
1. **Diagnosis:** Process killed with SIGSEGV / SIGABRT; systemd automatically restarts in $< 1\text{ s}$.
2. **C++ WAL Ingestion:** Native engine automatically reconstructs order states from `tango_store.db` WAL journal.
3. **Core Dump Inspection:**
   ```bash
   coredumpctl list
   coredumpctl gdb
   # Inside gdb: bt full
   ```
4. The suspected strategy is quarantined into `SHADOW_MODE` while the rest of the portfolio continues executing.

### Incident 4: Flash Crash / Liquidity Vacuum (`> 5%` move in `1 s`)
1. **Diagnosis:** Instantaneous price velocity $> 5\%$ or spread blowout $> 25\text{ bps}$.
2. **Automated Safety:** `FLASH_CRASH_COLLAR` trips; all entry signals rejected; resting stops converted to Collared IOC.
3. **Recovery Verification:**
   - Review 1-second markout curves and account maintenance margin ratio.
   - Inspect account for exchange Auto-Deleveraging (ADL) haircuts or unhedged dust.
   - Re-enable entries only after book depth returns to $> 50\%$ of historical 30-day baseline.

### Incident 5: Compromised Dependency / Suspicious Outbound Egress
1. **Diagnosis:** `nftables` drops an unauthorized outbound egress connection (`[NFTABLES-BLOCK-EXFIL]`).
2. **Automated Safety:** In-memory API keys purged immediately via `OPENSSL_cleanse`; global kill-switch trips.
3. **Remediation Protocol:**
   - Log into exchange via dedicated hardware key (YubiKey) from an air-gapped machine and delete existing API keys.
   - Verify SHA-256 binary hash against signed release artifact:
     ```bash
     sha256sum /home/user/tango/cpp/libfast_hft.so
     ```
   - Audit installed Python packages:
     ```bash
     pip check
     ```
