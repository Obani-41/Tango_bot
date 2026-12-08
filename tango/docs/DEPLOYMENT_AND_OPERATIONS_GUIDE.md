# TANGO QUANT SCALPING ENGINE: DEPLOYMENT & OPERATIONS GUIDE
## Production Engineering, Environment Setup, Gated Promotion, and Disaster Recovery Runbooks

---

## 1. System Requirements & Prerequisites

### 1.1 Hardware Specifications
* **Minimum (Paper / Backtest / Demo):** 2 CPU Cores (x86_64 or ARM64), 4 GB RAM, 20 GB NVMe SSD.
* **Recommended (Production Multi-Exchange Live):** 8 Cores (3.5+ GHz Intel Xeon / AMD EPYC), 16 GB RAM, 100 GB NVMe SSD, Co-located in AWS `ap-northeast-1` (Tokyo) or Equinix LD4 (London Slough) for sub-5ms latency to exchange matching engines.

### 1.2 Operating System & Toolchains
* **OS:** Linux (Ubuntu 22.04 LTS / 24.04 LTS, Debian 12, or AlmaLinux 9).
* **Compiler:** GCC 11+ or Clang 14+ with full C++20 standard library support.
* **Python:** Python 3.11, 3.12, or 3.13 with development headers (`python3-dev`).
* **Essential Utilities:** `make`, `gcc`, `g++`, `git`, `curl`, `jq`.

---

## 2. Directory Structure & Key Deliverables

```
/home/user/
├── scripts/
│   ├── ensure_dependencies.py     # Automated self-healing dependency check & auto-installer
│   ├── build_c_extensions.py      # Cross-platform compiler (supports .so, .dll, and .pyd)
│   ├── build_c_extensions.sh      # Linux/macOS C++20 shared library & C-extension compiler
│   ├── build_c_extensions.bat     # Windows C++ compiler counterpart
│   ├── start_prod.sh              # Linux/macOS production launcher with uvloop & -O2 flags
│   ├── start_prod.bat             # Windows production launcher counterpart
│   ├── run_tests.sh               # Linux/macOS test runner with auto-venv activation (23 tests)
│   ├── run_tests.bat              # Windows test runner counterpart
│   ├── deploy.sh                  # Linux/macOS automated zero-downtime deployment script
│   ├── deploy.bat                 # Windows automated deployment script counterpart
│   ├── run_deriv_demo_10m.py      # 10-Minute live simulated/demo Deriv tick scalper
│   └── benchmark.py               # Micro-benchmark test for latency & throughput
├── tango/
│   ├── api/                       # FastAPI REST endpoints & WebSocket broadcast hub
│   ├── backtest/                  # Event-driven backtesting, Walk-Forward & Monte Carlo
│   ├── core/                      # Data models, EventBus, fast_core (.so/.dll loader)
│   ├── cpp/                       # C++20 native acceleration engine & Python C-API source
│   ├── docs/                      # Architectural, Performance, and Operational guides
│   ├── exchanges/                 # Venue adapters (Binance, Exness, Kraken, Deriv) & rate limiters
│   ├── pipeline/                  # Static AST security scanner, Sandbox & Promotion Gates
│   ├── risk/                      # Non-bypassable 8-stage Risk Engine & Reading B State Machine
│   ├── storage/                   # High-performance SQLite WAL schema & repository
│   ├── strategies/                # Quantitative scalpers (OBI, PMM, CVD, Metals/FX, Deriv, Arb)
│   ├── tests/                     # Comprehensive pytest regression test suite (23 tests)
│   ├── ui/                        # Vintage pit-floor physical slip web dashboard (Black/Maroon)
│   └── main.py                    # Server launcher with auto-healing dependency checks
```

---

## 3. Automated Scripts & Tooling Reference

### 3.1 `deploy.sh` — Full Zero-Downtime Deployment
Executes all pre-flight checks, dependency verification, C++ compilation, test verification, and starts the service:
```bash
/home/user/scripts/deploy.sh
```

### 3.2 `build_c_extensions.sh` — Native Compilation Tool
Compiles both the C++20 dynamic library (`libfast_hft.so`) and the direct Python C-API extension (`fast_hft.so`) using optimization flags `-O3 -march=native -fPIC -shared -fno-rtti`:
```bash
/home/user/scripts/build_c_extensions.sh
```

### 3.3 `run_tests.sh` — Test Suite Verification
Recompiles native extensions and runs all 18 regression and integration tests with detailed failure reporting:
```bash
/home/user/scripts/run_tests.sh
```

### 3.4 `start_prod.sh` — Production Server Launcher
Launches the engine on `0.0.0.0:8000` with `PYTHONOPTIMIZE=2` and `uvloop`:
```bash
/home/user/scripts/start_prod.sh 0.0.0.0 8000
```

### 3.5 `benchmark.py` — Micro-Latency Benchmarker
Measures operations per second and nanosecond latency across micro-price, OBI, serialization, and ring buffers:
```bash
python3 /home/user/scripts/benchmark.py
```

---

## 4. Multi-Exchange Configuration (4 Active Venues)

Tango routes trades deterministically based on symbol syntax across the four active exchanges:

| Symbol Pattern | Target Exchange | Asset Class | Execution Mode |
| :--- | :--- | :--- | :--- |
| `BTC/USDT`, `ETH/USDT`, `SOL/USDT` | **Binance** | Crypto Spot & Perps | Maker limit quotes, low fee taker sweeps |
| `XAU/USD`, `XAG/USD`, `EUR/USD`, `GBP/USD` | **Exness** | Raw Metals & Major FX | FIX / MT5 bridge, raw spreads, lot sizing |
| `BTC/USD`, `ETH/USD` (Cross-Venue) | **Kraken** | Spot & Fiat / Arb | Arbitrage leg vs Binance, API-Sign v2 |
| `R_75`, `R_100`, `CRASH_1000`, `BOOM_500` | **Deriv** | Synthetic Volatility | High-frequency continuous tick scalping |

### Setting API Credentials
Configure environment variables or edit `/home/user/tango/exchanges/gateway.py`:
```bash
# Binance API Credentials
export BINANCE_API_KEY="your_binance_api_key"
export BINANCE_API_SECRET="your_binance_api_secret"

# Kraken API Credentials
export KRAKEN_API_KEY="your_kraken_api_key"
export KRAKEN_API_SECRET="your_kraken_api_secret"

# Exness Account Configuration
export EXNESS_ACCOUNT_ID="EXN-89410294"
export EXNESS_PASSWORD="your_exness_password"

# Deriv WebSocket Auth
export DERIV_APP_ID="1089"
export DERIV_API_TOKEN="your_deriv_token"
```

---

## 5. Quantitative Strategy Promotion Runbook

To prevent untested code from putting live capital at risk, Tango enforces a **3-Tier Promotion Gate Pipeline**:

```
+----------------------------------------------------------------------------------------------------+
|                                3-TIER STRATEGY PROMOTION LIFECYCLE                                 |
+----------------------------------------------------------------------------------------------------+

  [1. User Code Entry]
           |
           v
  [Static AST Analysis] --------(Disallowed import / eval)--------> REJECT & QUARANTINE
           | (Pass)
           v
  [Isolated Sandbox Run] -------(Exception / Memory leak)---------> REJECT & LOG
           | (Pass)
           v
  [Tier 1: Backtest Gate]
    - Sharpe Ratio >= 1.50
    - Max Drawdown <= 12.0%
    - Walk-Forward OOS Gap <= 20.0%
    - Monte Carlo P95 DD <= 15.0%
           | (Pass)
           v
  [Tier 2: Demo / Paper Soak]
    - Real-time market WebSocket feeds
    - Simulated broker execution
    - Min 25-50 verified paper fills
    - Reading B recovery dry-run tested
           | (Pass)
           v
  [Operator Sign-Off Gate] (UI Confirmation Modal required)
           | (Operator Sign-off)
           v
  [Tier 3: Live Capital Execution]
    - Reading B capital supervisory state machine active
    - Exchange OTR rate limiters active
```

---

## 6. Reading B Capital Allocation State Machine Guide

The **Reading B Capital-Allocation Engine** is a deterministic risk supervisory state machine that guarantees protection against drawdowns:

### 6.1 State Machine Rules
1. **Normal State ($1.0\times$ Sizing):** The strategy trades at full calculated sizing.
2. **Loss Threshold Trigger:** If a single position or cumulative intraday drawdown exceeds **$2.0\%$** of allocated strategy capital:
   * State immediately shifts to **PROBATION**.
   * Position sizing multiplier is reduced to **$0.25\times$** ($75\%$ reduction).
   * A **Recovery Target** of $3.0\times$ the triggering loss is computed:
     $$\text{Target} = 3.0 \times \text{Triggering Loss}$$
3. **Probation Recovery Cycle:**
   * The strategy continues trading strictly at $0.25\times$ risk.
   * Every profitable trade accumulates toward $\text{Recovered Profit}$.
   * **Restoration to Normal:** Once $\text{Recovered Profit} \ge \text{Target}$, normal $1.0\times$ sizing is restored automatically.
   * **Suspension Trigger:** If an additional $1.5\%$ loss is sustained while in Probation, the strategy is immediately shifted to **SUSPENDED**, requiring manual operator audit.
4. **Anti-Martingale Invariant:** Never under any circumstances does the system increase position size during a drawdown.

---

## 7. Emergency Runbooks & Disaster Recovery

### 7.1 Kill Switch (Emergency Stop)
* **Trigger via UI:** Click the red **PANIC STOP** button in the header bar.
* **Trigger via REST API:**
  ```bash
  curl -X POST http://localhost:8000/api/v1/killswitch \
       -H "Content-Type: application/json" \
       -d '{"reason": "Manual operator intervention"}'
  ```
* **Effect:** Instantly causes Rule 1 of the Risk Engine to reject all incoming signals. Existing open orders are preserved or liquidated based on operator setting.

### 7.2 Emergency 1-Click Position Closeout
* **Trigger via UI:** Under Dashboard $\to$ Active Positions, click **1-Click Close**.
* **Trigger via REST API:**
  ```bash
  curl -X POST http://localhost:8000/api/v1/positions/close \
       -H "Content-Type: application/json" \
       -d '{"symbol": "BTC/USDT", "exchange": "binance"}'
  ```
* **Effect:** Sends an immediate market order in the opposing direction to flatten exposure with top priority.

### 7.3 Crash Recovery & State Rebuild
Tango's Tier-2 synchronous write layer guarantees zero order loss:
1. If the server process dies abruptly (`kill -9`, kernel OOM, or power loss):
2. On restart, `Repository.rebuild_state()` queries the WAL database.
3. All pending orders and open positions are reconstructed in memory.
4. The background reconciliation task executes within 5 seconds to query exchange REST endpoints and synchronize any fills that occurred during downtime.

---

## 8. REST & WebSocket API Reference

### Key Endpoints:
* `GET /`: Serves responsive single-page trading dashboard.
* `GET /api/v1/system/telemetry`: Venue connectivity, event bus queue depth, and rate limiter status.
* `GET /api/v1/portfolio`: Balance, equity, open positions, and margin utilization.
* `GET /api/v1/orders`: Historical and currently open orders.
* `POST /api/v1/orders`: Submit manual order through the risk engine.
* `GET /api/v1/strategies`: Registered quantitative scalping strategies and active lifecycle tiers.
* `POST /api/v1/strategies/{id}/promote`: Promote strategy through Backtest $\to$ Paper $\to$ Live gates.
* `POST /api/v1/backtests`: Launch event-driven backtest with synthetic or historical data.
* `POST /api/v1/killswitch`: Activate global circuit breaker.
* `POST /api/v1/killswitch/deactivate`: Deactivate global circuit breaker.
* `POST /api/v1/system/reconcile`: Trigger immediate exchange ledger audit.
* `WS /ws/telemetry`: Real-time WebSocket streaming of ticks, L2 order books, fills, PnL, and risk alerts.
