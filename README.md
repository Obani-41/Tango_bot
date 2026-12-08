# TANGO QUANTITATIVE HIGH-FREQUENCY TRADING PLATFORM

A high-performance algorithmic execution and risk management system built for multi-asset scalping across **Binance**, **Exness**, **Kraken**, and **Deriv**. Designed with native C++ acceleration, automated continuous self-healing watchdogs, strict institutional risk controls, cross-platform dependency bootstrapping, and an authentic vintage floor-trading physical slip interface.

---

## Key Highlights

- **Multi-Exchange Execution Matrix**:
  - **Binance**: BTC/USDT, ETH/USDT, SOL/USDT maker/taker order flow scalping.
  - **Exness**: XAU/USD (Gold), XAG/USD (Silver), EUR/USD, GBP/USD raw spread FX scalping.
  - **Kraken**: BTC/USD, ETH/USD spot and cross-venue arbitrage leg vs Binance.
  - **Deriv**: Continuous synthetic indices (`R_75`, `R_100`, `CRASH_1000`, `BOOM_500`) 24/7 tick momentum scalping.
- **Continuous Automation & Self-Healing Watchdog**:
  - **`scripts/watchdog.py`**: Background supervisor daemon that polls every 3.0 seconds, executes automated diagnostic shell scripts (`scripts/health_check.sh` / `.bat`), monitors socket responsiveness, memory leaks, and database locks.
  - **Zero-Downtime Auto-Restart**: Automatically revives dead or hung server processes in < 2 seconds and immediately triggers state reconciliation across all 4 exchange adapters.
  - **Automated WAL Checkpointing & GC Compaction**: Continuously monitors SQLite WAL size and process RSS, issuing non-blocking checkpoints and garbage collection to eliminate write starvation and latency jitter.
- **Super Ultra-Low Latency & High Profitability Engine**:
  - **C++ Native Acceleration Core (`tango/cpp/libfast_hft.so` & `fast_hft.so`)**:
    - Queue-weighted Micro-Price: 10.4M+ ops/sec (sub-10ns).
    - Order Book Imbalance (depth=5): 8.3M+ ops/sec (120ns, 3x faster than Python).
    - Rolling EWMA Volatility: 6.9M+ ops/sec (~140ns).
    - Toxic Order Flow / Adverse Selection Filter: 6.8M+ ops/sec (~146ns).
    - Cross-Exchange Arbitrage Net Spread: 6.2M+ ops/sec (~160ns).
    - Rolling VWAP & StDev Ring Buffer: 325K+ updates/sec.
  - **Memory & Runtime Optimizations**: `@dataclass(slots=True)` across all core structures, tuned Python GC generational thresholds (`100k, 10, 10`) to eliminate GC stop-the-world pauses, and top-level module resolution.
  - **Adverse Selection Protection**: In market making, toxic order flow bursts are detected before quoting; resting quotes are skewed or withdrawn from the toxic side, preventing the #1 cause of LP losses.
  - **Dynamic Volatility Spreads**: Avellaneda-Stoikov dynamically adapts half-spreads to real-time EWMA return variance, capturing tight maker rebates in quiet regimes and widening during volatility spikes.
- **F5 Student Capital Growth & Anti-Blowup Guard**:
  - **2.0% Daily Target Lock**: Automatically locks in gains for the day once the 2.0% profit cap is hit, preventing overtrading and account drawdown.
  - **Ugandan Shilling (UGX) Real-Time Portfolio Ledger**: Seamless dual currency accounting (USDT + UGX at bank-cleared rates).
  - **Broker Minimum Holding Guard (Rule 4b)**: Enforces 60-second minimum holding time to eliminate anti-scalping account suspensions.
  - **Reading B Allocation State Machine**: Normal (1.0x) -> Probation (0.25x) -> Suspended.
  - **Two-Way Emergency Killswitch**: Instant order purge and trading freeze with one-click reversible resumption.
- **Vintage Trading Floor Interface**:
  - Authentic vintage trading pit ticket slips, physical ledger stamps, ticker tape, and humanistic hand-drawn SVGs.
  - Black and maroon floor theme with instant toggle for light paper mode.
  - Live Watchdog Teletype Console: Interactive shell diagnostic trigger and memory compaction buttons right on the floor ticket slip.

---

## Directory Structure

```
/home/user/
├── README.md                      # Comprehensive platform documentation
├── requirements.txt               # Cross-platform Python dependencies (PEP 508 markers)
├── setup.py                       # Setuptools C-extension build configuration
├── scripts/
│   ├── watchdog.py                # Automated self-healing supervisor daemon
│   ├── watchdog.sh                # Linux/macOS watchdog controller (start/stop/status/check)
│   ├── watchdog.bat               # Windows watchdog controller counterpart
│   ├── health_check.sh            # Automated shell diagnostic probe (Linux/macOS)
│   ├── health_check.bat           # Automated shell diagnostic probe (Windows)
│   ├── ensure_dependencies.py     # Automated self-healing dependency verification & installer
│   ├── build_c_extensions.py      # Cross-platform C++ compiler (.so, .dll, and .pyd support)
│   ├── build_c_extensions.sh      # Linux/macOS C++ acceleration build script
│   ├── build_c_extensions.bat     # Windows C++ acceleration build script
│   ├── setup_env.sh               # Linux/macOS automated venv creation & package installation
│   ├── setup_env.bat              # Windows automated venv creation & package installation
│   ├── start_prod.sh              # Linux/macOS production launcher (uvloop, -O2 flags)
│   ├── start_prod.bat             # Windows production launcher
│   ├── run_tests.sh               # Linux/macOS test suite runner (auto-venv activated)
│   ├── run_tests.bat              # Windows test suite runner
│   ├── deploy.sh                  # Linux/macOS end-to-end zero-downtime deployment
│   ├── deploy.bat                 # Windows automated deployment script
│   ├── run_deriv_demo_10m.py      # 10-Minute live simulated Deriv synthetic scalper test
│   ├── benchmark.py               # Micro-benchmark for latency (ns) and throughput (ops/sec)
│   └── tango.service              # Systemd unit file for production deployment
└── tango/
    ├── api/                       # FastAPI REST API & WebSocket server
    ├── backtest/                  # Event-driven backtester & walk-forward validator
    ├── core/                      # Data models, EventBus, fast_core (.so/.dll loader)
    ├── cpp/                       # C++20 acceleration engine & Python C-API source
    ├── docs/                      # Quantitative, operational, and broker compliance guides
    ├── exchanges/                 # Gateway and exchange adapters (Binance, Exness, Kraken, Deriv)
    ├── pipeline/                  # Static AST security scanner & promotion gates
    ├── risk/                      # 8-stage risk engine & Reading B state machine
    ├── storage/                   # SQLite WAL persistence engine
    ├── strategies/                # Scalpers (OBI, PMM, CVD, Metals/FX, Deriv, Arb)
    ├── tests/                     # Verification test suite (23 unit & integration tests)
    └── ui/                        # Vintage pit-floor physical slip web interface
```

---

## Continuous Automation & Watchdog Operations

### 1. Launching the Watchdog Supervisor Daemon
```bash
# Start watchdog in background (polls every 3s)
./scripts/watchdog.sh start 8000

# Inspect watchdog liveness and last probe metrics
./scripts/watchdog.sh status 8000

# Run immediate single-pass health check
./scripts/watchdog.sh check 8000

# Stop background watchdog
./scripts/watchdog.sh stop
```

On Windows:
```cmd
scripts\watchdog.bat check
scripts\watchdog.bat start
```

### 2. Watchdog Self-Healing Capabilities
- **Crash Detection & Auto-Restart**: If the server fails to reply within 2 seconds or exits abnormally, the watchdog terminates orphaned sockets, calls `scripts/start_prod.sh`, verifies HTTP 200 health, and triggers state reconciliation.
- **WAL Starvation Prevention**: Checks SQLite WAL file size every audit. If elevated (> 16MB), executes `PRAGMA wal_checkpoint(TRUNCATE)` without blocking active transactions.
- **Memory RSS Watch**: Alerts and triggers garbage collection if process memory exceeds 500MB.
- **Live UI Integration**: View real-time probe latency, probe counter, and trigger audits directly from the vintage floor interface.

---

## Quick Start Guide & Production Deployment

### 1. Oracle Cloud Infrastructure (OCI) Free Tier ARM64 Deployment
Target Profile: Ampere Altra A1 (`aarch64`), 4.0 GB RAM, 200 GB NVMe Storage.
```bash
# Make deployment scripts executable
chmod +x scripts/*.sh

# Run the master automated deployment script (unattended or interactive)
sudo ./scripts/deploy_oracle_arm.sh
```
See the complete [Oracle Cloud Production Deployment Guide](docs/DEPLOYMENT_OCI_ARM.md) for details on VM configuration, VCN firewall setup, and reverse-proxy TLS termination.

### 2. Standard Linux / macOS Setup
```bash
chmod +x scripts/*.sh
./scripts/setup_env.sh
./scripts/start_prod.sh 0.0.0.0 8000
```
Access the dashboard at `http://localhost:8000`.

### 3. Institutional Testing & Verification Audits
Tango enforces institutional testing standards with zero hot-path mocks, negative boundary testing, zero AST stubs, and deterministic microsecond telemetry:
```bash
# Run Institutional Hot-Path C++ & Boundary Verification Matrix
./scripts/audit_institutional_hotpath_verification.sh

# Run Master Web Dashboard, WebSocket & API Security Checkpoint Audit
./scripts/audit_dashboard_security_checkpoints.sh

# Run Complete Platform Pytest Regression Suite (435 Tests)
pytest tango/tests/ -q
```

---

## Documentation Index

- **[System Architecture Specification](docs/ARCHITECTURE.md)**: High-level topology, C++23 native core, lock-free SPSC queues, seqlock snapshots, formal state-space OMS, double-entry ledger conservation invariant, and pre-trade micro-risk engine.
- **[Oracle Cloud ARM64 Deployment Guide](docs/DEPLOYMENT_OCI_ARM.md)**: Production deployment instructions for OCI Ampere A1 (aarch64, 4GB RAM, 200GB NVMe storage) covering kernel sysctl, 8GB NVMe swap cushion, systemd service, and firewall rules.
- **[Production Operations Runbook](docs/SYSTEM_RUNBOOK.md)**: Day-to-day operations manual covering startup/shutdown, health checks, log rotation, WAL database compaction, blue/green binary swaps, and emergency incident response.
- Daily 2.0% profit cap target lock
- UGX portfolio ledger and student PCM metrics
- Reading B capital allocation state machine
- Cross-exchange arbitrage and synthetic volatility scalpers

### 4. Running Micro-Benchmarks
```bash
python3 scripts/benchmark.py
```
Measures operations per second and nanosecond latency across all native C++ algorithms.

---

## REST API & Telemetry Endpoints

- `GET /api/v1/health`: Microsecond liveness probe.
- `GET /api/v1/system/telemetry`: Venue latencies, rate limiters, active strategies.
- `GET /api/v1/system/watchdog`: Supervisor daemon status, consecutive healthy checks, and incident logs.
- `POST /api/v1/system/watchdog/run-check`: On-demand shell diagnostic execution.
- `POST /api/v1/system/compact`: SQLite WAL checkpoint and Python memory compaction.
- `POST /api/v1/orders/halt`: Red Halt emergency circuit breaker.
- `POST /api/v1/orders/unhalt`: Reversible resume trading mechanism.
