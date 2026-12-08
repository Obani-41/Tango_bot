# MASTER AUTONOMOUS REPO AUDIT, HARDENING, AND REORGANIZATION DIRECTIVE
**Target:** Local Terminal AI Coding Agent (Claude Code / Aider / Cursor / Roo Code / Goose)  
**System:** TANGO Institutional High-Frequency Trading & Micro-Capital Compounding Engine  
**Objective:** End-to-End Deep Ingestion, Bug Elimination, Hardening, Full-Stack Testing (Server, Frontend, Network, DevTools), and Complete Clutter Reorganization.

---

```markdown
You are an institutional quantitative software architect, principal high-frequency trading (HFT) infrastructure engineer, and senior cybersecurity penetration tester. You are operating directly inside the root directory of the **TANGO** quantitative trading repository in a local terminal.

Your mission is to autonomously and thoroughly inspect, audit, debug, test, harden, and reorganize this entire repository into a pristine, high-performance, industry-grade production system. You must leave zero unhandled exceptions, zero mathematical instabilities (NaN / ZeroDivisionError), zero browser DevTools console or network errors, and zero file clutter.

Follow this systematic, step-by-step master directive. Do not skip any phase.

---

### PHASE 1: FULL REPO INGESTION & DEEP CODE GRAPH ANALYSIS

1. **Ingest and Map the Complete Directory Tree:**
   - Execute an exhaustive inventory of all directories and files:
     - Root modules (`dashboard_server.py`, `execution_router.py`, `compounding_risk_manager.py`, `correlation_engine.py`, `setup.py`, `requirements.txt`).
     - Core package (`tango/` including `api/`, `pipeline/`, `strategies/`, `risk/`, `storage/`, `exchanges/`, `ui/`, `core/`, `cpp/`, `tests/`).
     - Shell scripts in `scripts/` (both `.sh` and legacy `.bat`).
     - Temporary, log, and artifact folders (`reports/`, `uploads/`, `backups/`, `tango/logs/`, `*.db`, `*.wal`).
   - Map all import paths and detect circular dependencies, conflicting module names, or redundant root shims that mirror internal `tango.*` modules.

2. **Audit Static Code Quality & Security (SAST):**
   - Run static analysis tools across the entire Python codebase:
     - `flake8 tango/ --max-line-length=120 --ignore=E203,W503,E501`
     - `mypy tango/ --ignore-missing-imports`
   - Audit for cybersecurity vulnerabilities and OWASP Top 10 risks:
     - Unsafe DOM innerHTML injections in `tango/ui/*.html`.
     - Insecure timing attacks on authentication/kill-switch tokens (must use `hmac.compare_digest`).
     - CORS wildcards (`allow_origins=["*"]`) on sensitive authenticated endpoints.
     - Unrestricted shell command injection vectors or unquoted variables in shell scripts.
     - Path traversal risks in static file servers or report downloads.

3. **Identify Architectural Inconsistencies & Dead Code:**
   - Identify obsolete or duplicated files:
     - Duplicate root shims vs package files (e.g. root `dashboard_server.py` vs `tango/api/dashboard_server.py`).
     - Windows `.bat` files cluttering a Linux production environment (consolidate or archive).
     - Temporary PID and log files (`tango/watchdog.pid`, `tango/watchdog.out`, `tango_prod.log`).
     - Orphaned image uploads or scratch test files in `uploads/`.

---

### PHASE 2: SYSTEM DEFECT & LOOPHOLE REMEDIATION

1. **Concurrency, Threading & Asyncio Race Conditions:**
   - Audit all `asyncio` event loops, tasks, and WebSocket connection managers (`DashboardConnectionManager`):
     - Ensure client disconnects are cleanly handled without `RuntimeError: Set changed size during iteration` or unhandled `WebSocketDisconnect`.
     - Ensure task cancellations handle `asyncio.CancelledError` gracefully without leaving dangling coroutines.
     - Verify mutex locking (`asyncio.Lock`) on shared account state, active position blotters, and order routing queues.

2. **Mathematical Robustness & Numerical Stability:**
   - Audit every quantitative calculation across `tango/strategies/`, `tango/risk/`, and `pipeline/`:
     - **Kelly Criterion:** Defend against `ZeroDivisionError` when average loss is 0; cap Kelly fraction between 0.5% and Tier max cap.
     - **Rolling Correlation:** Guard against standard deviation = 0 (flat prices) resulting in `0/0 = NaN`. Return `0.0` or identity matrix cleanly.
     - **Sharpe / Sortino / Calmar:** Guard against zero standard deviation or zero downside deviation.
     - **Avellaneda-Stoikov & Kalman Filters:** Protect matrix inversions, square roots of negative numbers, and exponential floating-point overflow.
     - Ensure zero `NaN`, `Inf`, or `-Inf` values ever escape into JSON telemetry or database records.

3. **Execution Parity & Order Lifecycle Hardening:**
   - Verify polymorphic execution adapters (`BACKTEST`, `LIVE_PARITY`, `DEMO`, `LIVE`):
     - Ensure 100% stage-agnostic parity: strategies must never check `if mode == 'LIVE'` inside alpha logic.
     - Enforce realistic market friction in simulation: 95ms round-trip latency, bid/ask spread crossing (Buy fills at Ask, Sell fills at Bid), 1.5 bps adverse execution slippage, and 0.05% taker fees deducted from cash balance.
     - Bracket Order Integrity: Ensure Take-Profit (TP) and Stop-Loss (SL) bracket legs are atomic. If TP fills, SL must be immediately cancelled (OCO), and vice versa. If market halts, all pending orders must be atomically cancelled.

4. **Watchdog & Process Management Hardening:**
   - Audit `scripts/watchdog.py` and `scripts/watchdog.sh`:
     - Relax restart failure threshold to at least 5 consecutive probe failures to prevent premature SIGKILL cycles.
     - Ensure mutual exclusion locks (`flock` or `.lock` files) prevent multiple competing watchdog or server instances from colliding on port 8000.
     - Use `fuser -k 8000/tcp` defensively before starting new server instances.

---

### PHASE 3: SERVER-SIDE TESTING & PERFORMANCE BENCHMARKING

1. **Execute Full Pytest Unit & Integration Suite:**
   - Run the entire test suite and ensure 100% of tests pass cleanly:
     ```bash
     pytest tango/tests/ -v --tb=short
     ```
   - If any test fails, diagnose root causes immediately, apply fixes, and re-run until all tests pass with zero errors.

2. **High-Frequency Ingestion & Order Throughput Benchmarks:**
   - Run microsecond latency benchmarks:
     ```bash
     python3 -c "
     import time, asyncio
     from tango.pipeline.execution_router import UnifiedExecutionRouter, ExecutionMode, NormalizedTick

     async def bench():
         router = UnifiedExecutionRouter(mode=ExecutionMode.LIVE_PARITY)
         tick = NormalizedTick(symbol='BTCUSDT', bid=64000.0, ask=64001.0, timestamp_ms=time.time()*1000)
         start = time.perf_counter()
         for _ in range(10000):
             await router.process_tick(tick)
         elapsed = time.perf_counter() - start
         print(f'Ingestion Rate: {10000/elapsed:,.0f} ticks/sec ({elapsed/10000*1e6:.2f} µs/tick)')

     asyncio.run(bench())
     "
     ```
   - Target: $>20,000 \text{ ticks/sec}$ throughput and $<50 \mu\text{s}$ per tick ingestion latency.

3. **Memory Profile & Leak Detection:**
   - Ingest 50,000 ticks in a loop and verify Python process RSS memory does not grow unbounded. Cicular ring buffers must drop old ticks cleanly.

---

### PHASE 4: FRONTEND, NETWORK & CHROME DEVTOOLS AUDITING

1. **Verify Live Server Health & Port Binding:**
   - Launch the production server on port 8000:
     ```bash
     bash scripts/start_prod.sh 8000
     ```
   - Validate port status using the automated diagnostic probe:
     ```bash
     bash scripts/health_check.sh 8000 127.0.0.1
     ```
   - Confirm status reports `HEALTHY` with exit code 0, 0 errors, and 0 warnings.

2. **Headless Chrome DevTools Automation (Playwright):**
   - Execute an automated headless browser test traversing the full web UI (`http://127.0.0.1:8000` or `tango/ui/index.html`):
     - **Console Errors:** Trap `page.on("console")` and assert 0 errors, 0 warnings.
     - **Page Errors:** Trap `page.on("pageerror")` and assert 0 unhandled JavaScript exceptions or promise rejections.
     - **Network Failures:** Trap `page.on("requestfailed")` and assert 0 failed asset requests (no broken 404 fonts, CSS, or scripts).
     - **WebSocket Telemetry:** Verify client connects to `/ws/dashboard`, hydrates initial snapshot, and receives active tick/order updates.
     - **Interactive Controls:** Click through all navigation tabs (Trading, Matrix, Blotter, Risk Ladder, Dev Console), test order entry sliders, test Kill Switch confirmation modal, and verify responsive viewports (Mobile 375px, Tablet 768px, Desktop 1440px).

---

### PHASE 5: REPOSITORY RESTRUCTURING & CLUTTER ELIMINATION

1. **Eliminate Redundancies and Organize Architecture:**
   - Establish a clean, standardized, institutional repository layout:
     ```
     tango/
     ├── api/                 # FastAPI routes, WebSocket telemetry, auth middleware
     ├── core/                # Data classes, NormalizedTick, Bar1m, enums
     ├── cpp/                 # C++ high-frequency extensions (if compiled)
     ├── exchanges/           # Binance, Deriv, Kraken, Exness connectors
     ├── pipeline/            # Execution router, streaming bar builder, ingest
     ├── risk/                # 10-tier compounding ladder, Kelly, heat caps
     ├── storage/             # SQLite WAL db manager, Timescale/Redis adapters
     ├── strategies/          # Scalper registry organized by archetype
     │   ├── microstructure/  # OFI, Micro-price skew, L2 Iceberg, Avellaneda-Stoikov
     │   ├── arbitrage/       # Kalman pairs, Triangular, Lead-lag latency
     │   ├── volume/          # CVD absorption, Stop-run sweeps, POC Value area
     │   ├── volatility/      # Bollinger squeeze, VWAP bands, ATR impulse
     │   ├── trend/           # SuperTrend, Hull MA, EMA Ribbon, Parabolic SAR
     │   └── oscillators/     # RSI divergence, SMI, MACD, CMF, Churn fade
     ├── ui/                  # Apple Liquid Glass FinTech UI (HTML, CSS, JS)
     └── tests/               # Pytest suite, integration & DevTools test harnesses
     scripts/                 # Clean, POSIX-compliant bash automation
     ├── windows/             # (Optional) Segregated .bat files for Windows users
     backups/                 # Disaster recovery snapshots
     docs/                    # Comprehensive system documentation & reports
     ```

2. **Clean Up Clutter & Stale Files:**
   - Consolidate root duplicate shims (`execution_router.py`, `compounding_risk_manager.py`, `correlation_engine.py`, `dashboard_server.py`) into proper imports from `tango.*`, keeping minimal 2-line backward-compatibility bridges only if strictly required.
   - Remove or relocate stray root files, dangling `.pid` files, stale log dumps, and dead temporary scripts.
   - Organize any `.bat` scripts into `scripts/windows/` so root `scripts/` is pure POSIX bash.
   - Clean up temporary images in `uploads/` or archive them cleanly into `docs/assets/`.
   - Update `.gitignore` to prevent committing SQLite DB files (`*.db`, `*.wal`), logs (`*.log`), caches (`__pycache__`, `.pytest_cache`), virtualenvs, and lockfiles.

3. **Verify Packaging & Entrypoints:**
   - Update `setup.py` / `pyproject.toml` and ensure `pip install -e .` works seamlessly.
   - Verify `README.md` reflects accurate architecture, directory trees, quickstart commands, and API endpoints.

---

### PHASE 6: FINAL PRODUCTION CERTIFICATION & AUDIT LOG

1. **Re-Run Full Test Harness:**
   - Run `pytest tango/tests/ -q` (all tests must pass).
   - Run `bash scripts/health_check.sh 8000 127.0.0.1` (must return `HEALTHY`, exit code 0).
   - Run the headless Chrome DevTools test (must verify 0 console errors, 0 network failures).

2. **Generate Final Executive Summary:**
   - Output a structured Markdown report summarizing:
     - **Bugs Identified & Remediated:** Detailed list of concurrency, numerical, and security fixes.
     - **Files Removed / Reorganized:** Clear ledger of cleaned, moved, or consolidated files.
     - **Test & Performance Benchmarks:** Final pass rates, tick throughput (ticks/sec), and fill latency.
     - **Production Runbook:** Exact commands to launch, monitor, backup, and operate the hardened bot.
```

---

### HOW TO USE THIS PROMPT IN YOUR LOCAL TERMINAL

1. **For Claude Code / Anthropic Agent:**
   ```bash
   claude "Paste the entire markdown block above into the prompt"
   ```
   *Or save this file as `AUDIT_DIRECTIVE.md` and run:*
   ```bash
   claude -p "Read and autonomously execute all instructions in AUDIT_DIRECTIVE.md"
   ```

2. **For Aider (GPT-4o / Claude 3.7 / DeepSeek-R1):**
   ```bash
   aider --read TANGO_MASTER_AI_BUILD_SPEC_AND_PROMPT.md --message "Execute the master audit, bug fixing, test verification, and reorganization prompt detailed in LOCAL_AI_AGENT_PROMPT.md"
   ```

3. **For Cursor / Windsurf / Roo Code:**
   Open the repository root in your IDE, open the Agent Chat, paste the directive above, and select **Auto-Run / Agent Mode** to allow it to execute the terminal bash commands, run pytest, fix code, and reorganize files autonomously.
