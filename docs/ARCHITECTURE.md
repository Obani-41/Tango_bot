# Tango HFT: Institutional Architecture Specification

---

## 1. High-Level Architectural Topology

Tango HFT is designed as an institutional, multi-venue quantitative trading engine. It merges the ultra-low latency, deterministic memory ownership, and SIMD hardware acceleration of **ISO C++23** with the quantitative modeling, event routing, and dashboard orchestration of **Python 3.13**.

```
+----------------------------------------------------------------------------------------------------+
|                                    TANGO HFT SYSTEM ARCHITECTURE                                   |
+----------------------------------------------------------------------------------------------------+
|                                                                                                    |
|  [ MARKET DATA FEEDS ]     [ REST / FIX GATEWAYS ]        [ WEB DASHBOARD / OPERATIONAL CONTROL ]   |
|   Binance / OKX / Bybit      Deribit / Coinbase              FastAPI + WebSockets + CSWSH Token    |
|             |                         |                                       |                    |
|             v                         v                                       v                    |
|  +--------------------+    +--------------------+                  +--------------------+          |
|  | Wire Framing & TCP |    | Enclave Key Vault  |                  | Dashboard Server   |          |
|  | Keepalive (C++23)  |    | AES-256-GCM / HMAC |                  | REST / WS (Py3.13) |          |
|  +--------------------+    +--------------------+                  +--------------------+          |
|             |                         |                                       |                    |
|             +------------+------------+---------------------------------------+                    |
|                          |                                                                         |
|                          v                                                                         |
|  +-----------------------------------------------------------------------------------------------+ |
|  |                        C++23 NATIVE HFT ACCELERATION CORE (libfast_hft.so)                    | |
|  |                                                                                               | |
|  |  [ Lock-Free SPSC Ring ]   [ SoA Level-2 Order Book ]   [ Formal State-Space OMS ]            | |
|  |  Cache-line aligned (64B)  prices[16], quantities[16]   Deterministic transition matrix       | |
|  |                                                                                               | |
|  |  [ Fast Double-Entry Ledger ]    [ Pre-Trade Micro Risk ]     [ Invariant Silicon Timekeeping ] | |
|  |  Exact conservation invariant   < 1.0 us Fat-Finger & VPIN   cntvct_el0 / rdtsc nanoseconds    | |
|  +-----------------------------------------------------------------------------------------------+ |
|                          |                                                                         |
|                          | Shared Memory / ctypes Zero-Copy Boundary                               |
|                          v                                                                         |
|  +-----------------------------------------------------------------------------------------------+ |
|  |                               PYTHON 3.13 CONTROL & RISK PLANE                                | |
|  |                                                                                               | |
|  |  [ Execution Router ]           [ Portfolio Margin Manager ]   [ Circuit Breakers ]             | |
|  |  Smart Order Routing (SOR)      SPAN / Cross-Margin Matrix     Drawdown & Toxicity Halts        | |
|  |                                                                                               | |
|  |  [ SQLite WAL Persistence ]     [ Cryptographic Audit WAL ]    [ SRE Incident Command ]         | |
|  |  MMAP 256MB / Cache 64MB        SHA-256 Provenance Ledger      Automated Health & Watchdogs     | |
|  +-----------------------------------------------------------------------------------------------+ |
|                                                                                                    |
+----------------------------------------------------------------------------------------------------+
```

---

## 2. The Hybrid Interoperability Boundary

To eliminate the latency penalties and Garbage Collector (GC) pauses typical of pure-Python trading bots, Tango separates hot-path execution from control-plane logic:

1. **Hot Path (100% Native C++23)**:
   - Order book parsing, depth snapshot updating, micro-price calculation.
   - Order Flow Imbalance (OFI), Volume-Synchronized Probability of Toxicity (VPIN).
   - OMS state machine validation and double-entry ledger invariant checking.
   - Pre-trade risk rule validation (sub-microsecond execution budget).
2. **Control & Strategy Plane (Python 3.13 Asyncio)**:
   - High-level execution algorithms (TWAP, VWAP, adaptive inventory skewing).
   - Strategy pipeline dispatch, exchange authentication, rate-limit budgeting.
   - WebSocket broadcast to front-end UI and REST API management.
3. **Zero-Copy Memory Interop**:
   - Data structures shared between C++ and Python are cache-line aligned (`alignas(64)`).
   - Direct memory pointers are passed via `ctypes` without serialization (JSON or pickle are never used on the hot path).

---

## 3. Order Management System (OMS) & Formal State Machine

The Tango OMS is built upon a formally model-checked state machine that eliminates edge-case deadlocks and concurrency hazards:

### Formal States:
- `PENDING_NEW (0)`: Order dispatched to exchange, awaiting wire acknowledgement.
- `NEW (1)`: Order accepted and live on the book.
- `PENDING_REPLACE (2)`: Amend request in-flight.
- `REPLACED (3)`: Order successfully updated.
- `PARTIALLY_FILLED (4)`: Cumulative filled quantity $> 0$ and $<$ total order quantity.
- `PENDING_CANCEL (5)`: Cancel request dispatched, awaiting exchange confirmation.
- `CANCELED (6)`: [Terminal] Order definitively dead on exchange.
- `FILLED (7)`: [Terminal] Order 100% matched and settled.
- `EXPIRED (8)`: [Terminal] Order expired (TTL, IOC, or FOK).
- `REJECTED (9)`: [Terminal] Order rejected by gateway or risk engine.

### Critical Race-Condition Resolutions:
1. **In-Flight Fill vs. Cancel Request**:
   When an order is in `PENDING_CANCEL (5)` and an incoming execution fill arrives before the exchange processes the cancel, the OMS transitions safely to `PARTIALLY_FILLED (4)` or `FILLED (7)`. If a subsequent `CANCEL_REJECT (6)` arrives, the system does not deadlock.
2. **Terminal State Idempotency**:
   Late-arriving network packets on terminal states (`CANCELED`, `FILLED`, `EXPIRED`, `REJECTED`) are absorbed idempotently without corrupting internal state.
3. **Immediate Fill (IOC)**:
   Immediate-or-Cancel orders that match immediately on submission transition directly from `PENDING_NEW (0)` to `FILLED (7)` upon fill receipt.

---

## 4. Double-Entry Accounting Ledger & Conservation Invariant

To guarantee institutional financial integrity, every fill, fee, funding payment, and position adjustment is committed to the C++ double-entry ledger.

### The Fundamental Conservation Invariant:
$$\Delta \text{Equity}_t = \text{Equity}_t - \text{Equity}_0 = \sum \text{Realized PnL} + \sum \text{Unrealized PnL} - \sum \text{Fees} + \sum \text{Funding}$$

- **Precision**: 64-bit integer fixed-point accounting or IEEE-754 double precision with epsilon bound $\le 10^{-8}$ (1 satoshi).
- **Leakage Detection**: If an order fills without corresponding cash debits or position credits, the invariant check halts execution immediately and raises an emergency circuit breaker.

---

## 5. Microstructure Toxicity & Risk Architecture

Tango incorporates institutional microstructure defenses to prevent toxic adverse selection:

1. **Volume-Synchronized Probability of Toxicity (VPIN)**:
   Measures toxicity from the imbalance between buy-initiated and sell-initiated volume buckets. When VPIN exceeds the configured threshold ($> 0.75$), aggressive quote widths widen or cancel orders automatically.
2. **Order Flow Imbalance (OFI)**:
   Tracks changes in bid and ask size at the top of the book across consecutive tick events. High OFI indicates toxic flow, triggering inventory skew reduction.
3. **Pre-Trade Risk Engine**:
   - Fat-finger protection: rejects orders exceeding max size or deviating $> 2.0\%$ from the consolidated micro-price.
   - Max portfolio drawdown: hard stop if daily drawdown exceeds $3.0\%$.
   - Cumulative short/long leverage caps per asset and across exchanges.

---

## 6. Persistence & Storage Layer

```text
+-------------------+      WAL Stream      +------------------------+
| Tango Core Engine | -------------------> | tango_store.db-wal     |
+-------------------+                      +------------------------+
         |                                             |
         | Direct Read / MMAP                          | Autocheckpoint (1000 pgs)
         v                                             v
+-------------------+                      +------------------------+
| 256MB Memory Map  |                      | tango_store.db (Disk)  |
+-------------------+                      +------------------------+
```

- **Journal Mode**: `PRAGMA journal_mode = WAL;` (Write-Ahead Logging ensures concurrent reader non-blocking behavior).
- **Synchronous Level**: `PRAGMA synchronous = NORMAL;` (optimal balance between zero data loss and maximum throughput).
- **Memory Mapping**: `PRAGMA mmap_size = 268435456;` (256 MB memory-mapped pages for instant access).
- **Cache Size**: `PRAGMA cache_size = -64000;` (Strict 64MB RAM limit, perfectly suited for 4GB RAM systems).

---

## 7. Web Dashboard & Security Architecture

1. **Cross-Site WebSocket Hijacking (CSWSH) Defense**:
   All incoming WebSocket handshakes must carry a valid Bearer token and originate from an authorized domain explicitly whitelisted in `TANGO_ALLOWED_ORIGINS`.
2. **Monotonic Sequence IDs**:
   Every WebSocket message broadcast from the server increments a uint64 sequence counter. If the client detects a missing ID, it triggers an immediate snapshot recovery.
3. **Content Security Policy (CSP)**:
   Strict HTTP headers forbid unauthorized scripts, `unsafe-eval`, or foreign object embeddings.
4. **Optimistic Action Endpoint**:
   UI button actions (Emergency Halt, Cancel All, Close Position) return immediate cryptographic receipts and update the interface optimistically, reconciling with backend state upon arrival of confirmation events.
