

## TANGO
Hybrid Multi-Asset Algorithmic Trading System
Final Architecture & Build Specification — v1.0
Merging OctoBot, Hummingbot & Jesse AI design patterns into one event-driven, modular, $0-
infrastructure trading engine.
Prepared for: Development Team · AI Coding Agents (Claude Opus 4.8 / Fable 5 · GPT o3) · Investors
## August 24, 2026  •  Confidential Draft — For Internal & Diligence Use

## ⚠ Important Disclaimer — Read First
This document is a software architecture and engineering specification. It is not financial,
investment, or legal advice, and nothing in this document — including the illustrative return
scenarios in Section 12 — is a promise, projection, or guarantee of profit. Algorithmic trading
involves substantial risk of loss, including total loss of deployed capital. Cryptocurrency, margin,
and futures trading carry additional risk from volatility, leverage, and liquidation. Past backtest or
paper-trading performance never guarantees future results. Anyone deploying real capital against
this system should do so only with funds they can afford to lose, and should seek independent
financial and legal advice appropriate to their jurisdiction before going live.
## 1. Executive Summary
Tango is a modular, event-driven, asynchronous trading system that runs multiple concurrent strategies
— trend-following and market-making from day one — across a nine-symbol portfolio spanning crypto
spot/margin/futures, gold, and long-term equities. It is designed to run entirely on free-tier infrastructure,
to let strategies be added as plain Python code (by a developer, a contributor, or an AI coding model)
without touching core system code, and to promote every strategy through a disciplined backtest →
shadow → live pipeline before it is trusted with capital.
For the developer / AI coding agent building this system
This document is the authoritative build specification. It should be read alongside four companion source
files already produced during design: core_models.py (data models & interfaces), strategy_engine.py
(StrategyManager, RegimeDetector, SignalCombiner), pmm_adapter.py (market-making strategy
reference implementation), and backtest_engine.py (SimulatedClock, HistoricalReplaySource,
SimulatedBroker). Sections 3–9 below extend those files with database schemas, API contracts, and UI
specifications needed to build the remaining ~70% of the system. Where this document and a companion
file disagree, this document is authoritative — it reflects the final, scope-locked design.
For investors / non-technical readers
QuestionAnswer
What is Tango?Software that watches crypto, futures, gold, and stock markets continuously and automatically
enters/exits trades according to pre-tested rules ("strategies"), with multiple layers of automated
risk control.
What makes it
different?
It combines the strengths of three established open-source trading frameworks (OctoBot's
plugin flexibility, Hummingbot's execution discipline, Jesse AI's research rigor) into one system,
and runs on $0 of infrastructure cost — see Section 2.
Is it live yet?No. This document specifies the system to be built. Section 11 defines the exact testing gates
— including a minimum 1–2 month paper-trading soak — that must pass before any real capital
is placed at risk.
Tango — Final Architecture & Build Specification v1.0 | Page 2 of 32

What is the
expected
return?
Unknown until real backtesting and paper trading are complete. Section 12 explains how the
system is intended to generate profit and provides a transparent modeling framework — not a
promise of specific numbers.
Tango — Final Architecture & Build Specification v1.0 | Page 3 of 32

- The Zero-Dollar Budget Factor — and Why It
## Directly Improves Net Returns
Every dollar Tango does not spend on infrastructure is a dollar that is not subtracted from trading returns.
This is not a minor operational footnote — for a retail-scale bot, fixed infrastructure cost is frequently the
difference between a strategy that is net-profitable and one that is not, because trading edges at retail
scale are typically thin and fee-sensitive.
Typical cost itemCommon paid optionTango's $0 approach
Compute (24/7 bot
process)
$20–$150/mo VPSOracle Cloud Always Free tier (4 OCPU / 24GB ARM,
free indefinitely)
Database$15–$50/mo managed
## Postgres
Self-hosted Postgres in Docker Compose, or free tier
(Supabase/Neon)
Historical market data$50–$500+/mo data
vendor
Binance Vision free historical dumps + free exchange
## REST/WS
NotificationsPaid SMS/email APITelegram Bot API (free, no volume cap for personal use)
CI/testing infrastructurePaid CI minutes at scaleGitHub Actions free tier (Section 11.7)
Charting libraryPaid charting SDKTradingView Lightweight Charts (free, open-source)
Why this matters more than it sounds
Consider a strategy with a genuine (validated, out-of-sample) edge producing 1.5% net-of-fees
monthly return on deployed capital. A $100/month infrastructure bill is immaterial against $50,000 of
capital, but is meaningfully corrosive against $2,000–$10,000 of capital — a realistic starting
stake for an individual operator. At $2,000 deployed, $100/month is a 5% monthly cost drag, which
can consume the entire edge of a modest strategy before a single trade is even considered.
Removing this drag doesn't create profit out of nothing — the strategy still has to be genuinely
edge-positive — but it removes a fixed, guaranteed headwind that would otherwise apply
regardless of how well the strategies perform.
The honest trade-off, stated plainly: $0 infrastructure is not free of risk. Free tiers can change terms,
single-node deployment is a single point of failure (mitigated in Section 8's crash-recovery design, not
eliminated), and self-hosted Postgres/Redis require the operator to handle their own backups. Section 13
treats this as an explicit, tracked risk rather than glossing over it.
Tango — Final Architecture & Build Specification v1.0 | Page 4 of 32

## 3. Core Design Principles
One Strategy interface, three execution contexts. The exact same strategy code runs unmodified
in backtest, paper (testnet), and live trading. This is the single most important guarantee in the
system — it's what makes strategy validation results trustworthy.
Event-driven, not polling-driven. Every component reacts to typed events on a central bus rather
than calling each other directly, so components can be added, removed, or hot-swapped
independently.
Plugins over hardcoding. Strategies — whether built-in, pasted by a user, or generated by an AI
model — are discovered and loaded the same way. Adding a strategy never requires editing core
system files.
Fail closed on risk. Every trade intent passes through the Risk Manager. There is no code path —
including manual/dashboard-triggered trades — that bypasses it.
Modular monolith, not microservices. One (or a few) Docker containers, communicating over a
well-defined event-bus boundary that could later be split into separate services, but isn't, because the
operational cost of real microservices isn't justified at this scale (full rationale in the architecture
discussion this document consolidates).
## 1.
## 2.
## 3.
## 4.
## 5.
Tango — Final Architecture & Build Specification v1.0 | Page 5 of 32

## 4. Final System Architecture
This is the scope-locked architecture: Yahoo Finance, FRED, and the TradingView webhook receiver
discussed in earlier design iterations are REMOVED from v1 to keep the data-ingestion surface focused
on what's actually needed (Binance for all live/paper data, across spot/margin/futures). The capital-
allocation state machine (Reading B) is ADDED to the Risk Manager as a first-class, permanent
component. Strategy submission now includes a NEW UI code-paste path alongside file upload.
FIGURE 1 — Tango Component Architecture (v1, scope-locked)
Binance WS/REST
(spot · margin · futures)→
## Data Ingestion
## & Normalizer→
## Event Bus
(asyncio.Queue + Redis Streams)
## Feature Engine→
## Strategy Manager
(RegimeDetector · SignalCombiner · Confidence Tracker)→
## Risk Manager
(exposure caps · Reading B probation)
## ↓
## Execution Gateway
(OMS + Binance connector)→
## Postgres
(synchronous write)→
## Redis Streams
(durable fan-out)→
## Portfolio Manager
## Backtesting Engine↔
## Learning / Optimization Layer
(Optuna + walk-forward + Monte Carlo)↔
## Strategy Submission Pipeline
(paste-code UI · sandbox · AI generator)
FastAPI + Web UI↔Telegram Notifier↔Monitoring & Logs
## Component Responsibility Table
ComponentResponsibilityStatus
Data IngestionBinance WS/REST only (spot, margin, futures). Normalizes
to canonical Bar  /Tick schema.
narrowed
## Event Busfinal
Tango — Final Architecture & Build Specification v1.0 | Page 6 of 32

Tier-1 asyncio.Queue for the hot trading path; Tier-2 Redis
Streams for durability/fan-out, written to after Postgres
(Section 8).
Strategy ManagerOwns all strategy instances per (symbol, timeframe); regime-
based + confidence-based weighting; hot-swap lifecycle.
final (see
strategy_engine.py)
## Strategy
## Submission
## Pipeline
Static analysis → sandbox execution → backtest gate →
shadow trading → confidence-tracked promotion. Now
includes browser paste-code UI (Section 9).
new
Risk ManagerNon-bypassable gate on every signal; exposure/leverage
caps; circuit breakers; Reading B capital-allocation state
machine (Section 8).
Reading B added
## Execution
## Gateway
Order lifecycle state machine; idempotent submission; rate
limiter; Postgres-synchronous-write-before-publish.
final
Portfolio ManagerAuthoritative balances/positions/PnL; rebuilds from Postgres
on boot (crash recovery).
final
## Backtesting
## Engine
Event-driven replay reusing live Strategy/Risk code;
SimulatedBroker with next-bar-fill anti-lookahead rule.
final (see
backtest_engine.py)
## Learning/
## Optimization Layer
Optuna sweeps, walk-forward validation, Monte Carlo
resampling (Section 11.4).
final
## Yahoo Finance /
FRED adapters
Multi-source macro/equity data ingestion.removed from v1 — see
## Section 14
TradingView
webhook receiver
Inbound alert-to-signal bridge.removed from v1 — see
## Section 14
Web UI / APIFastAPI + WebSocket; full charting/backtesting dashboard;
strategy paste-code editor.
expanded
## Notification
## Service
Telegram only in v1 (Proton Mail deferred — see Section 14
rationale).
simplified
Tango — Final Architecture & Build Specification v1.0 | Page 7 of 32

## 5. Core Interfaces — Build Reference
These are implemented in full in the companion source files produced during design. A developer or AI
coding agent building Tango should treat these as the ground truth for method signatures; this table is a
navigation aid, not a replacement.
FileContainsKey types
core_models.pyAll shared data
models and
behavioral contracts
Bar  ,  Signal,  Position,  Portfolio,  Order,  Event family
(MarketDataEvent,  SignalEvent,  RiskEvent,
OrderEvent,  FillEvent),  ExecutionContext Protocol,
Strategy ABC,     ExchangeAdapter Protocol
strategy_engine.pyMulti-strategy
orchestration
StrategyManager,  StrategyHandle,  LifecycleState,
RegimeDetector,  HeuristicRegimeDetector,
RegimeWeightPolicy,  SignalCombiner,
WeightedVotingCombiner,  StackingCombiner
pmm_adapter.pyReference market-
making strategy
(ported from
Hummingbot PMM)
HummingbotPMMAdapter
backtest_engine.pyTime-simulated
backtesting
SimulatedClock,  HistoricalReplaySource,
SimulatedBroker,  BacktestHarness
Build order recommendation for the implementing developer/agent
1) Implement core_models.py exactly as specified — every other module depends on it. 2)
Implement BacktestContext/PaperContext/LiveContext as three concrete classes satisfying
ExecutionContext (not yet written in full — see Section 6.4 for the missing piece). 3) Wire
backtest_engine.py end-to-end first and prove a trivial strategy backtests correctly before writing
any live connector code — this catches architecture bugs when the cost of a mistake is a re-run,
not a real order. 4) Only then build the live Data Ingestion / Execution Gateway against Binance
Testnet. 5) Layer the Strategy Submission Pipeline and Web UI last.
5.1 The missing piece: ExecutionContext implementations
Three concrete classes must be written, all satisfying the same ExecutionContext Protocol from
core_models.py:
## Class
now()   returns
emit_signal()
routes to
get_recent_bars()
reads from
BacktestContextSimulatedClock.current_timeDirectly into the
backtest pipeline's
signal queue
In-memory replay buffer
(bars seen so far only —
no future leakage)
Tango — Final Architecture & Build Specification v1.0 | Page 8 of 32

PaperContextReal wall-clock
datetime.now(UTC)
Live event bus, but
Execution Gateway is
configured against
Binance Testnet base
URL/keys
Live rolling buffer fed by
real Testnet WS data
LiveContextReal wall-clock
datetime.now(UTC)
Live event bus,
## Execution Gateway
against Binance
production base URL/
keys
Live rolling buffer fed by
real production WS data
Note the deliberate symmetry: PaperContext and    LiveContext are identical except for which Binance base URL/key-pair the
underlying ExchangeAdapter is constructed with. This is what makes "promote from paper to live" a configuration change, not a
code change — and it is why testnet and live API keys must be stored in strictly separate config profiles (Section 6.5), so a config
mistake can never point paper-mode logic at a live key.
Tango — Final Architecture & Build Specification v1.0 | Page 9 of 32

- Database Schema (PostgreSQL)
All DDL below is the authoritative v1 schema. Types use NUMERIC (not    FLOAT) for anything monetary —
floating point rounding errors are unacceptable in a ledger. Every table that participates in crash recovery
(Section 8) is written to synchronously and transactionally by the Execution Gateway before any event
reaches the bus.
## 6.1 Strategy Registry & Confidence Tracking
CREATE TABLE strategies (
strategy_id      TEXT PRIMARY KEY,
display_name     TEXT NOT NULL,
archetype        TEXT NOT NULL CHECK (archetype IN
## ('trend_following','mean_reversion','market_making','arbitrage')),
source_type      TEXT NOT NULL CHECK (source_type IN
## ('native','user_submitted','ai_generated')),
submitted_by     TEXT,                       -- user id, or model name if ai_generated
created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
## );
CREATE TABLE strategy_versions (
version_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
strategy_id      TEXT NOT NULL REFERENCES strategies(strategy_id),
version_label    TEXT NOT NULL,               -- e.g. "v3", "v2+cfg"
source_code      TEXT NOT NULL,                -- full Python source (pasted or generated)
param_schema     JSONB NOT NULL,
params           JSONB NOT NULL,
static_analysis_passed  BOOLEAN NOT NULL DEFAULT false,
sandbox_test_passed     BOOLEAN NOT NULL DEFAULT false,
backtest_gate_passed     BOOLEAN NOT NULL DEFAULT false,
lifecycle_state  TEXT NOT NULL DEFAULT 'warming_up' CHECK (lifecycle_state IN
## ('warming_up','shadow','live','draining','rejected','suspended')),
created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
promoted_to_live_at TIMESTAMPTZ,
UNIQUE(strategy_id, version_label)
## );
CREATE TABLE strategy_confidence (
strategy_id      TEXT PRIMARY KEY REFERENCES strategies(strategy_id),
alpha            NUMERIC NOT NULL DEFAULT 1,   -- Beta-Bernoulli posterior (Section 3,
addendum)
beta             NUMERIC NOT NULL DEFAULT 1,
trade_count      INTEGER NOT NULL DEFAULT 0,
updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
## );
Tango — Final Architecture & Build Specification v1.0 | Page 10 of 32

## 6.2 Orders, Fills, Positions, Portfolio
CREATE TABLE orders (
client_order_id  UUID PRIMARY KEY,             -- generated client-side (idempotency key)
exchange_order_id TEXT,
symbol           TEXT NOT NULL,
side             TEXT NOT NULL CHECK (side IN ('long','short','flat')),
order_type       TEXT NOT NULL CHECK (order_type IN
## ('market','limit','stop_loss','stop_limit','take_profit','oco')),
quantity         NUMERIC NOT NULL,
price            NUMERIC,
stop_price       NUMERIC,
status           TEXT NOT NULL CHECK (status IN
## ('pending_create','open','partially_filled','filled',
## 'canceled','rejected','failed')),
filled_quantity  NUMERIC NOT NULL DEFAULT 0,
avg_fill_price   NUMERIC,
strategy_id      TEXT REFERENCES strategies(strategy_id),
mode             TEXT NOT NULL CHECK (mode IN ('backtest','paper','live')),
created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
updated_at       TIMESTAMPTZ
## );
CREATE INDEX idx_orders_symbol_status ON orders(symbol, status);
CREATE INDEX idx_orders_strategy ON orders(strategy_id);
CREATE TABLE fills (
fill_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
client_order_id  UUID NOT NULL REFERENCES orders(client_order_id),
fill_quantity    NUMERIC NOT NULL,
fill_price       NUMERIC NOT NULL,
fee              NUMERIC NOT NULL DEFAULT 0,
fee_asset        TEXT NOT NULL DEFAULT 'USDT',
filled_at        TIMESTAMPTZ NOT NULL DEFAULT now()
## );
CREATE INDEX idx_fills_order ON fills(client_order_id);
CREATE TABLE positions (
symbol           TEXT PRIMARY KEY,
side             TEXT NOT NULL CHECK (side IN ('long','short','flat')),
quantity         NUMERIC NOT NULL,
entry_price      NUMERIC NOT NULL,
leverage         NUMERIC NOT NULL DEFAULT 1,
realized_pnl     NUMERIC NOT NULL DEFAULT 0,
strategy_id      TEXT REFERENCES strategies(strategy_id),
opened_at        TIMESTAMPTZ NOT NULL,
updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
## );
CREATE TABLE portfolio_snapshots (
snapshot_id      BIGSERIAL PRIMARY KEY,
taken_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
cash_balances    JSONB NOT NULL,               -- {"USDT": "10234.55", ...}
total_equity_usdt NUMERIC NOT NULL,
open_position_count INTEGER NOT NULL
## );
CREATE INDEX idx_portfolio_snapshots_time ON portfolio_snapshots(taken_at DESC);
Tango — Final Architecture & Build Specification v1.0 | Page 11 of 32

6.3 Risk, Regime & Capital-Allocation State (Reading B)
CREATE TABLE risk_events (
event_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
decision         TEXT NOT NULL CHECK (decision IN
## ('approved','resized','rejected','circuit_breaker')),
strategy_id      TEXT REFERENCES strategies(strategy_id),
symbol           TEXT,
reason           TEXT,
created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
## );
CREATE TABLE regime_history (
id               BIGSERIAL PRIMARY KEY,
symbol           TEXT NOT NULL,
regime           TEXT NOT NULL CHECK (regime IN
## ('trending_up','trending_down','ranging',
## 'high_volatility','low_volatility')),
detected_at      TIMESTAMPTZ NOT NULL DEFAULT now()
## );
-- Reading B: capital-allocation state machine (Section 8). Applies per
-- strategy AND at the whole-portfolio level (portfolio row has
-- strategy_id = NULL).
CREATE TABLE capital_allocation_state (
id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
strategy_id       TEXT REFERENCES strategies(strategy_id),   -- NULL = portfolio-wide
state             TEXT NOT NULL DEFAULT 'normal' CHECK (state IN
## ('normal','probation','suspended')),
size_multiplier   NUMERIC NOT NULL DEFAULT 1.0,   -- e.g. 0.25 while in probation
triggering_loss    NUMERIC,                        -- the loss that caused probation
recovered_profit   NUMERIC NOT NULL DEFAULT 0,      -- profit earned back since probation
began
recovery_target     NUMERIC,                        -- 3x triggering_loss, per Reading B
entered_state_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
UNIQUE(strategy_id)
## );
Tango — Final Architecture & Build Specification v1.0 | Page 12 of 32

## 6.4 Backtesting, Config & Auth
CREATE TABLE backtest_runs (
run_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
strategy_version_id UUID NOT NULL REFERENCES strategy_versions(version_id),
symbol           TEXT NOT NULL,
timeframe        TEXT NOT NULL,
start_date       DATE NOT NULL,
end_date         DATE NOT NULL,
fee_rate         NUMERIC NOT NULL,
slippage_bps     NUMERIC NOT NULL,
status           TEXT NOT NULL DEFAULT 'queued' CHECK (status IN
## ('queued','running','completed','failed')),
created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
completed_at     TIMESTAMPTZ
## );
CREATE TABLE backtest_results (
run_id           UUID PRIMARY KEY REFERENCES backtest_runs(run_id),
total_return_pct  NUMERIC,
sharpe_ratio      NUMERIC,
sortino_ratio     NUMERIC,
calmar_ratio      NUMERIC,
max_drawdown_pct  NUMERIC,
win_rate_pct      NUMERIC,
trade_count       INTEGER,
walk_forward_oos_gap  NUMERIC,      -- in-sample vs out-of-sample performance delta
monte_carlo_p05_return NUMERIC,      -- 5th percentile of resampled outcomes (Section
## 11.4)
monte_carlo_p95_return NUMERIC,      -- 95th percentile
full_metrics_json JSONB
## );
CREATE TABLE config_profiles (
profile_name     TEXT PRIMARY KEY,               -- 'testnet' | 'live'
exchange_base_url TEXT NOT NULL,
api_key_ref      TEXT NOT NULL,                    -- reference into secrets store, never
the raw key
max_concurrent_positions INTEGER NOT NULL DEFAULT 9,
created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
## );
CREATE TABLE users (
user_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
email            TEXT UNIQUE NOT NULL,
password_hash    TEXT NOT NULL,
role             TEXT NOT NULL DEFAULT 'operator' CHECK (role IN ('operator','viewer')),
created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
## );
CREATE TABLE notifications_log (
id               BIGSERIAL PRIMARY KEY,
channel          TEXT NOT NULL CHECK (channel IN ('telegram')),
event_type       TEXT NOT NULL,
payload          JSONB NOT NULL,
sent_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
delivery_success BOOLEAN
## );
Tango — Final Architecture & Build Specification v1.0 | Page 13 of 32

Why    client_order_id is the primary key on orders   , not a serial ID
This is the same idempotency key the Execution Gateway generates client-side per
core_models.py's Order dataclass. Making it the primary key means a retried submission after a
dropped connection is a natural INSERT ... ON CONFLICT DO NOTHING at the database layer —
double-orders are structurally prevented, not just avoided by convention.
Tango — Final Architecture & Build Specification v1.0 | Page 14 of 32

- API Endpoints (FastAPI)
All endpoints under /api/v1 require an authenticated session (Section 6.4 users table) except the
WebSocket feed's initial handshake, which authenticates via token. There is deliberately no inbound
webhook endpoint in v1 (TradingView webhook removed, Section 14).
## 7.1 Strategies
Method & PathPurpose
GET /api/v1/strategiesList all strategies with current lifecycle state and confidence score
POST /api/v1/strategies/
paste
New.    Body: {name, archetype, symbol, timeframe, source_code,
params}. Runs static analysis synchronously and returns pass/fail immediately;
on pass, queues sandbox test + backtest gate as a background job and returns a
version_id to poll.
POST /api/v1/strategies/
upload
Same pipeline as /paste, via file upload instead of pasted text — kept for parity
with programmatic/CI submission.
GET /api/v1/strategies/
## {id}/versions/
## {version_id}/status
Poll validation pipeline progress (static_analysis → sandbox → backtest_gate →
shadow → live)
POST /api/v1/strategies/
## {id}/promote
Manually promote a strategy that has passed its shadow-period gate from
SHADOW to LIVE (operator confirmation required — never automatic)
POST /api/v1/strategies/
## {id}/deactivate
Triggers hot-swap-out lifecycle (on_deactivate, order cleanup, removal)
GET /api/v1/strategies/
## {id}/confidence
Current Beta-Bernoulli confidence score and trade history
## 7.2 Backtesting
Method & PathPurpose
POST /api/v1/backtestsLaunch a backtest run: {strategy_version_id, symbol, timeframe,
start_date, end_date, fee_rate, slippage_bps}
GET /api/v1/backtests/
## {run_id}
Run status + full metrics once complete (Sharpe, Sortino, Calmar, drawdown,
walk-forward OOS gap, Monte Carlo percentile bands)
GET /api/v1/backtests/
compare?run_ids=a,b,c
Side-by-side comparison payload for the Backtest Lab UI (Section 9.3)
POST /api/v1/backtests/
## {run_id}/optimize
Launch an Optuna parameter sweep seeded from this run's config
Tango — Final Architecture & Build Specification v1.0 | Page 15 of 32

## 7.3 Portfolio, Positions, Orders
Method & PathPurpose
GET /api/v1/portfolioCurrent equity, cash balances, open position count
GET /api/v1/portfolio/history?
range=30d
Equity curve series for charting
GET /api/v1/positionsAll open positions with unrealized PnL
GET /api/v1/orders?status=openOrder table, filterable by status/symbol/strategy
DELETE /api/v1/orders/
## {client_order_id}
Manual cancel — still routes through Risk Manager's audit trail, not a
raw exchange call
## 7.4 Risk & Regime
Method & PathPurpose
GET /api/v1/risk/stateCurrent capital-allocation state (Normal/Probation/Suspended) per strategy and
portfolio-wide
GET /api/v1/risk/
events?since=24h
Recent risk breach/rejection log
GET /api/v1/regime?
symbol=BTC/USDT
Current detected regime and recent regime history
POST /api/v1/
killswitch
Immediately halts all new order approvals system-wide; existing protective stop
orders remain live on the exchange. Requires explicit confirmation payload.
## 7.5 Config & Auth
Method & PathPurpose
POST /api/v1/auth/login /  logoutSession auth
GET/PUT /api/v1/config/
profiles/{name}
Read/update testnet vs. live profile settings (never returns raw API
keys, only references)
GET/PUT /api/v1/config/risk-
limits
Exposure caps, max concurrent positions, circuit breaker thresholds
7.6 WebSocket
PathPurpose
WS /ws/
live
Proxies the Redis Streams durability tier to the browser: live fills, position updates, risk events, regime
changes — powers the real-time dashboard without polling.
Tango — Final Architecture & Build Specification v1.0 | Page 16 of 32

- Risk Manager — Final Design (Reading B
## Integrated)
Following the design discussion on capital recovery policy, Reading B is the adopted design: a capital-
allocation state machine that reduces size and requires demonstrated recovery after a loss, and explicitly
never increases stake size to chase a loss.
Reading A — rejected, documented here so it is not accidentally rebuilt later
Increasing position size after a loss to "force" faster recovery (a Martingale-family approach) is not
implemented anywhere in Tango. A sufficiently long losing streak — which will eventually occur
even for a genuinely positive-expectancy strategy — combined with escalating stake size is a well-
documented mechanism for account ruin, not a risk mitigation. This is a permanent design
constraint, not a placeholder.
FIGURE 2 — Capital Allocation State Machine (per-strategy AND portfolio-wide)
## NORMAL
full size multiplier (1.0×)— loss exceeds threshold →
## PROBATION
reduced size (e.g. 0.25×)
PROBATION— cumulative recovered profit ≥ 3× triggering loss, at probation size →
back to NORMAL
PROBATION— further losses breach hard stop →
## SUSPENDED
manual review required
8.1 Rule Chain (applied in order, first rejection wins)
Global circuit breaker — max daily loss %, max consecutive-loss count → full portfolio halt.
Portfolio exposure cap — hard max_concurrent_positions = 9; a 10th position is rejected
regardless of individual signal quality.
Asset-class sub-ruleset — leverage/liquidation-distance checks for margin/futures; market-hours
gating for equities; none of these apply to spot crypto.
Capital-allocation state check (Reading B) — looks up capital_allocation_state for this strategy
(and portfolio-wide); applies size_multiplier to the proposed position size. If state is suspended,
reject outright.
Volatility-adjusted sizing — ATR-based position sizing applied after the above multiplier, never
before (so probation always compounds with, never overrides, normal risk-based sizing).
## 1.
## 2.
## 3.
## 4.
## 5.
Tango — Final Architecture & Build Specification v1.0 | Page 17 of 32

## 8.2 Trigger & Recovery Logic
def on_position_closed(strategy_id, realized_pnl, capital_state):
if realized_pnl < 0:
loss = abs(realized_pnl)
if loss >= PROBATION_THRESHOLD_PCT * allocated_capital(strategy_id):
capital_state.state = "probation"
capital_state.size_multiplier = 0.25
capital_state.triggering_loss = loss
capital_state.recovery_target = loss * 3      # 3-to-1 ratio, as REQUESTED,
capital_state.recovered_profit = 0             # applied as a GATE, never a stake
multiplier
elif capital_state.state == "probation":
capital_state.recovered_profit += realized_pnl
if capital_state.recovered_profit >= capital_state.recovery_target:
capital_state.state = "normal"
capital_state.size_multiplier = 1.0
elif cumulative_probation_losses(strategy_id) >= HARD_STOP_PCT *
allocated_capital(strategy_id):
capital_state.state = "suspended"     # requires manual /api/v1/strategies/{id}/
promote-style review
Note precisely where the "3×" ratio from the original request is used: as the exit condition from probation (Section 8.2's
recovery_target), computed and earned at the reduced 0.25× size — never as a reason to increase size. This preserves the
requested behavior (losses must be meaningfully earned back before full risk-taking resumes) while removing the ruin mechanism.
Tango — Final Architecture & Build Specification v1.0 | Page 18 of 32

- UI/UX Design
Built as a FastAPI-served single-page app. Charting uses TradingView's free, open-source Lightweight
Charts library. Code editing uses Monaco Editor (the same free, open-source editor component that
powers VS Code) for syntax highlighting and inline error markers on the paste-strategy screen.
## 9.1 Page Map
PageContents
DashboardLive equity curve, open positions table, current regime per symbol, capital-allocation state
indicators (Normal/Probation/Suspended badges), recent fills feed
StrategiesList with lifecycle-state badges (Warming Up / Shadow / Live / Draining / Suspended),
confidence score, archetype filter
## Strategy Editor
new
Monaco code editor, paste or type a Python Strategy subclass directly, live static-analysis
feedback, "Run Validation" button that kicks off sandbox + backtest gate, progress indicator
Backtest LabConfigure and launch a backtest run; side-by-side run comparison; equity curve overlay;
Monte Carlo percentile band chart
Risk CenterCircuit breaker status, capital-allocation state machine visualization per strategy, risk event log
SettingsTestnet/Live profile switch (with a hard visual warning when Live is selected), risk-limit
configuration, Telegram bot linking
9.2 Strategy Editor — Paste-Code Feature (detailed)
FIGURE 3 — Paste-Strategy Submission Flow
User pastes Python code
into Monaco editor→POST /api/v1/strategies/paste→
Static AST analysis
(import allowlist)
Sandboxed execution
(no network, CPU/mem/time limits)→
Backtest gate
## (min Sharpe/drawdown)→
StrategyManager:
## WARMING_UP → SHADOW → LIVE
This is exactly the same pipeline as programmatic submission (Section 4's Strategy Submission Pipeline)
— the UI is a front-end onto the identical validation path, not a shortcut. A strategy pasted through the
browser gets no less scrutiny than one submitted via API or generated by an AI model. The editor shows
real-time feedback at each stage (red underline for a disallowed import, inline error for an interface-
Tango — Final Architecture & Build Specification v1.0 | Page 19 of 32

conformance failure, a progress bar for the backtest gate which runs as a background job since it can
take from seconds to a few minutes depending on date range).
UI-specific risk to design around
A paste-code feature is the most direct path for a mistake (or malicious input, if this is ever exposed
beyond a single trusted operator) to reach the sandboxed execution layer. The static-analysis +
sandboxing rigor from Section 4 is not optional here — it is the only thing standing between "paste
code in a text box" and arbitrary code execution risk. Do not relax the sandbox for the UI path as a
"convenience" — it should be identically strict to the file-upload and AI-generation paths.
## 9.3 Backtest Lab — Comparison View
Renders 2–4 backtest runs' equity curves overlaid on one Lightweight Charts panel, with a metrics table
beneath (Sharpe, Sortino, Calmar, max drawdown, win rate, walk-forward OOS gap) and a Monte Carlo
percentile band (Section 11.4) shown as a shaded region around the primary run's equity curve, so a user
visually sees the range of plausible outcomes, not just one path.
Tango — Final Architecture & Build Specification v1.0 | Page 20 of 32

## 10. Removed Features (v1 Scope Cuts)
FeatureReason removed from v1Revisit?
## Yahoo Finance
adapter
Unofficial/unauthenticated access with no SLA; adds a second data-
quality surface (corporate actions, split/dividend adjustment) before the
core crypto/futures loop is proven
v2 candidate,
## Section 14
FRED macro data
adapter
Point-in-time correctness (ALFRED vintages) is a real correctness burden
not worth taking on before v1 strategies are validated
v2 candidate,
## Section 14
TradingView
webhook receiver
Adds an authenticated inbound attack surface and a second signal-entry
path to secure and test, for a feature not yet load-bearing to any v1
strategy
v2 candidate,
## Section 14
None of these were removed because they were bad ideas — they were removed to keep the v1 build
surface focused on the components that are actually load-bearing for the core trend-following + market-
making crypto/futures/gold/equities loop. Re-adding them later is additive (new adapters implementing
the existing MarketDataSource Protocol), not a redesign.
Tango — Final Architecture & Build Specification v1.0 | Page 21 of 32

## 11. Testing Strategy
## 11.1 Testing Pyramid
FIGURE 4 — Tango Testing Pyramid
Read bottom-to-top: most tests are cheap, fast, run-on-every-commit unit tests. Each layer up is slower, more expensive,
and gates progressively larger amounts of real risk — culminating in a mandatory paper-trading soak before any layer
above it is permitted to touch real capital.
## 11.2 Unit Tests
TargetWhat's testedTooling
Data modelsSignal.confidence bounds validation, Order
required-field validation per order type,
Position.unrealized_pnl arithmetic
correctness (long vs. short sign)
pytest +  hypothesis (property-based:
random valid/invalid inputs)
InterfacesEvery    Strategy subclass conforms to the ABC;
every    ExchangeAdapter implementation
(including SimulatedBroker) satisfies the
Protocol via runtime_checkable isinstance
checks
pytest, mypy strict mode in CI
Risk rulesEvery rule in the chain (Section 8.1) tested in
isolation with parametrized boundary cases:
exactly at the 9-position cap, one over, exactly at
circuit-breaker threshold, probation size-
multiplier arithmetic, suspended-state hard
rejection
pytest.mark.parametrize, target 100%
branch coverage on risk_manager.py
specifically (higher bar than the rest of the
codebase, given it's the non-bypassable
gate)
## Chaos & Live Soak
Paper Trading (1–2 months)
Backtest + Walk-Forward + Monte Carlo
Integration Tests (Binance Testnet)
Unit Tests (interfaces, models, risk rules) — hundreds, run on every commit
Tango — Final Architecture & Build Specification v1.0 | Page 22 of 32

SignalCombinerWeighted voting arithmetic with known inputs/
expected outputs; threshold edge cases
pytest
## Regime
detector
Fixture bar sequences with known ADX/ATR
shape → expected regime classification
pytest with recorded historical fixtures
## 11.3 Integration Tests — Binance Testnet
Full order round-trip: submit market order → confirm fill via user-data-stream → verify FillEvent
reaches Portfolio Manager → verify Postgres row matches.
Limit order placement, partial fill handling, and cancel — verify OrderStatus transitions match the
state machine exactly.
WS reconnect: forcibly drop the testnet WS connection mid-test, verify auto-reconnect with backoff
and no missed fills (reconciliation job catches any gap).
Idempotency: submit the same client_order_id twice deliberately, verify no duplicate order results.
Rate-limit behavior: intentionally burst requests near Testnet's rate limit, verify the token-bucket
limiter delays rather than drops.
Testnet ≠ live liquidity
Binance Testnet order books are thin and unrepresentative of live spread/depth. Integration tests
here validate mechanics (order lifecycle, reconnect, idempotency) — they do not validate strategy
profitability, which is what backtesting and paper trading are for.
11.4 Backtesting, Walk-Forward Validation & Monte Carlo
Realistic fees/slippage:SimulatedBroker (Section 5) applies Binance's actual fee tiers and a
configurable slippage-bps model; backtest results reported both with and without fees/slippage so the
cost drag is visible, not hidden in one blended number.
Walk-forward validation: rolling train/out-of-sample windows (e.g. 6 months train → 1 month OOS,
rolled forward across the full history). A strategy is only eligible for the backtest gate if its OOS
performance doesn't show a large gap versus in-sample — a large gap is treated as an overfitting
signal, not noise to average away.
Monte Carlo resampling: block-bootstrap resampling of the backtest's own trade sequence (not
synthetic price generation) to produce a distribution of possible equity curves from the same
underlying trade edge, reporting P5/P50/P95 return and drawdown bands. This answers "how much
does this result depend on the exact order trades happened to occur in," which a single equity curve
cannot.
## 11.5 Paper Trading (1–2 Months Minimum)
Runs against Binance Testnet using PaperContext — identical strategy code to live, real (if thin) order
book mechanics, no capital at risk. Minimum soak period exists specifically because backtests cannot
## •
## •
## •
## •
## •
## •
## •
## •
Tango — Final Architecture & Build Specification v1.0 | Page 23 of 32

exercise real-time WS reconnects, real API rate-limit behavior under sustained load, or real clock-drift/
latency effects — these only show up under sustained real operation.
## 11.6 Chaos Testing
## Fault
injected
HowExpected system behavior
## WS
disconnect
mid-position
Kill the WS connection process/
socket deliberately
Auto-reconnect with backoff; reconciliation job detects
any missed fills against exchange truth on reconnect
## Simulated
429/418 rate-
limit
Wrapper around ExchangeAdapter
that injects rate-limit errors on a
schedule
Token-bucket limiter backs off; approved orders queue
and retry rather than being silently dropped
Partial fillsTestnet naturally produces some;
supplement with a fault-injecting
adapter that forces partial fills on
command
OMS correctly tracks filled_quantity vs.   quantity,
doesn't double-count on the eventual full fill
## Postgres
downtime
Stop the Postgres container mid-runExecution Gateway's synchronous write blocks/retries
rather than silently proceeding to publish on the bus
without a durable record
## Redis
downtime
Stop the Redis container mid-runTrading loop (Tier-1 asyncio.Queue) continues
functioning; only durability fan-out (UI, Monitoring)
degrades — proves the Tier-1/Tier-2 split (from the live
event-flow design) actually isolates the hot path
Process crash
mid-position
kill -9 the main process with open
positions
On restart, Portfolio Manager rebuilds state from
Postgres correctly before accepting new events (Section
8, crash recovery)
Free tooling: Toxiproxy (open-source, free) for network-level fault injection between the bot and Redis/Postgres; custom Python
wrapper classes for exchange-side fault injection (no paid chaos-engineering platform needed).
11.7 GitHub Actions CI on a $0 Budget
Public repositories get unlimited free GitHub Actions minutes; private repositories get 2,000 free minutes/
month on the free plan — sufficient for a project this size if jobs are kept efficient (cache dependencies,
don't run the full walk-forward suite on every commit).
Tango — Final Architecture & Build Specification v1.0 | Page 24 of 32

## # .github/workflows/ci.yml
name: Tango CI
on: [push, pull_request]
jobs:
unit-tests:
runs-on: ubuntu-latest
steps:
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
with: {python-version: '3.11'}
- run: pip install -r requirements.txt --break-system-packages
- run: pytest tests/unit --cov=tango --cov-report=xml
- run: mypy tango/ --strict
integration-tests:
runs-on: ubuntu-latest
needs: unit-tests
env:
BINANCE_TESTNET_KEY: ${{ secrets.BINANCE_TESTNET_KEY }}
BINANCE_TESTNET_SECRET: ${{ secrets.BINANCE_TESTNET_SECRET }}
steps:
- uses: actions/checkout@v4
- run: pytest tests/integration --testnet
nightly-backtest-regression:
runs-on: ubuntu-latest
if: github.event_name == 'schedule'
steps:
- uses: actions/checkout@v4
- run: python scripts/run_regression_backtests.py
- # fails the build if any LIVE strategy's rolling backtest
# metrics drift beyond a configured tolerance -- catches silent
# data/logic drift before it reaches live capital
on:
push: {}
pull_request: {}
schedule:
- cron:'0 3 * * *'# nightly regression run
Binance Testnet API keys are stored as GitHub encrypted secrets — never committed, and structurally
separate from the live-key secrets used only in the deployed Compose stack, never in CI.
Tango — Final Architecture & Build Specification v1.0 | Page 25 of 32

11.8 Go-Live Checklist — Hard Gates
Every item below must be checked before any LIVE (real-money) API key is configured
☐ 100% of Risk Manager branch coverage in unit tests, all passing
☐ All integration tests passing against Binance Testnet, including chaos scenarios (Section
## 11.6)
☐ Every candidate strategy has passed walk-forward validation with an acceptable in-sample/
out-of-sample gap (defined and documented per-strategy, not a single global number)
☐ Monte Carlo P5 return/drawdown bands reviewed and accepted by the operator — not just
the median case
☐ Minimum 1–2 months continuous paper trading completed with no unresolved reconciliation
discrepancies
☐ Crash-recovery drill performed at least once against the paper-trading deployment (kill the
process mid-position, verify correct state rebuild)
☐ Kill switch tested end-to-end (dashboard → API → Risk Manager halt) in paper mode
☐ Telegram notifications verified firing correctly for risk breaches and fills in paper mode
☐ Testnet and live API keys confirmed stored in structurally separate config profiles, with a UI
warning visible when "Live" profile is active
☐ Capital-allocation state machine (Reading B) exercised at least once in paper mode with a
deliberately induced loss, confirming probation/recovery logic behaves as specified
☐ Initial live capital sized as an amount the operator can genuinely afford to lose in full
## •
## •
## •
## •
## •
## •
## •
## •
## •
## •
## •
Tango — Final Architecture & Build Specification v1.0 | Page 26 of 32

- How Profit Is Generated — and a Modeling
Framework, Not a Promise
Read this before the tables below
No code has been run against real or historical market data yet — this document is a build
specification, not a completed, validated system. Any specific percentage figures below are
illustrative placeholders demonstrating how to reason about returns once real backtest data
exists   , not predictions. Presenting confident numeric return forecasts for a system that hasn't been
backtested would be fabricated precision, not analysis, and I'm not going to do that. This is not
financial advice.
12.1 The actual mechanisms by which each strategy type is intended to generate
return
## Strategy
type
Profit mechanismPrimary cost that eats into it
## Trend-
following
Captures sustained directional price moves;
profits scale with trend magnitude and
duration
Whipsaw losses in choppy/ranging markets;
slippage on entries/exits during fast moves
## Mean-
reversion
Captures price reverting toward a statistical
mean after a deviation
Tail risk when a "reversion" is actually the start of a
new trend (structurally dangerous, sized down
accordingly by regime weighting)
## Market-
making
Captures the bid-ask spread repeatedly by
providing liquidity; profit is per-trade small
but high-frequency
Inventory risk / adverse selection in fast-moving
markets (paused entirely in HIGH_VOLATILITY
regime, Section 4)
## Futures
## (funding-
aware)
Can additionally capture funding-rate
payments on perpetual futures when
structurally favorable, independent of price
direction
Funding rate can flip against the position;
liquidation risk under leverage
12.2 Illustrative Modeling Framework (placeholder numbers, explicitly labeled)
Once real walk-forward-validated backtest results exist, the same framework used in Section 11.4's
Monte Carlo output should populate a table shaped like this — shown here with clearly fictional numbers
purely to illustrate the method, not to forecast an outcome:
## Scenario
Assumed annualized
Sharpe (illustrative only)
1-month P5–P95 return
band (illustrative only)
12-month P5–P95 return
band (illustrative only)
Conservative0.5 (placeholder)-4% to +3% (placeholder)-15% to +20% (placeholder)
Moderate1.0 (placeholder)-3% to +5% (placeholder)-10% to +35% (placeholder)
Tango — Final Architecture & Build Specification v1.0 | Page 27 of 32

## Optimistic
## (unvalidated)
1.5 (placeholder)-2% to +7% (placeholder)-5% to +55% (placeholder)
The width of these bands (not their center) is the actually important output of Section 11.4's Monte Carlo process — a strategy
whose P5 outcome is a severe loss is a different risk proposition than its P50 "expected" number would suggest on its own,
regardless of asset class or strategy type.
12.3 What actually determines real-world outcome (in order of importance)
Whether the strategies have genuine out-of-sample edge — determined only by walk-forward
validation and live paper trading, not by in-sample backtest performance, which is the easiest
number to (unintentionally) overfit to.
Fee and slippage drag — genuinely material at retail trade sizes and frequencies, especially for
market-making and shorter-horizon strategies; this is why Section 11.4 mandates reporting fee-
inclusive results, not fee-free ones.
Regime persistence — a strategy weight table tuned to historical regime behavior (Section 4/7 of
the earlier design discussion) is a hypothesis about how markets will keep behaving, not a certainty;
crypto market structure has shifted multiple times historically.
Capital deployed vs. fixed costs — directly addressed by the $0-infrastructure design (Section 2):
removing fixed cost drag doesn't create edge, but it removes a guaranteed headwind against
whatever edge is genuinely present.
Discipline under the Section 8 risk framework — the capital-allocation state machine and circuit
breakers exist specifically to bound the downside of the scenarios where the above assumptions turn
out wrong, which will happen for some subset of strategies some of the time.
## 1.
## 2.
## 3.
## 4.
## 5.
Tango — Final Architecture & Build Specification v1.0 | Page 28 of 32

- Design Review — Potential Flaws and
## Mitigations
An honest accounting of where this design is weakest, worked through deliberately rather than glossed
over.
#  FlawMitigation adopted / still open
1  Single-node deployment remains a single point of failure
even with Postgres-backed crash recovery — a full VM/disk
loss (not just a process crash) loses everything, since the
design has no off-machine backup by default.
Open — recommend adding: a scheduled,
automated Postgres dump to a second free-
tier location (e.g., a free-tier object storage
bucket) as a v1.1 addition, not deferred to v2.
2  The sandboxing design in Section 4/9 (static AST analysis +
subprocess isolation) reduces but does not eliminate
arbitrary-code-execution risk — sophisticated sandbox
escapes exist for any subprocess-level isolation short of a
real VM/gVisor-grade boundary.
Mitigated for v1 scope: acceptable given the
operator is submitting their own or trusted
strategies in v1 (no public multi-tenant
marketplace yet). Must be hardened
(container-level isolation, e.g. gVisor or
Firecracker microVMs) before ever exposing
strategy submission to untrusted third parties
— flagged explicitly as a v2+ prerequisite, not
optional polish.
3  HeuristicRegimeDetector as specified in the design
discussion uses placeholder ADX/ATR values — the real
indicator math must be implemented and itself backtested (a
regime detector that misclassifies regimes silently degrades
every downstream weighting decision).
Action for build phase: the regime detector
needs its own unit test suite with labeled
historical fixture data (Section 11.2) before it's
trusted to gate strategy weights — treat it with
the same rigor as a strategy, not as static
plumbing.
4  SimulatedBroker's next-bar-fill rule is only as precise as
the chosen bar resolution — a 1h backtest bar can't tell you
whether a limit touch happened before or after some other
intrabar event, which matters most for market-making and
scalping strategies.
Mitigation: use finer-resolution (1m or tick-
level) replay specifically for market-making/
scalping strategy validation, even though this
is slower to run — documented as a per-
strategy-type backtest configuration choice,
not a fixed global setting.
5  Redis Streams consumer-group ordering across multiple
independent readers (UI, Monitoring) is only guaranteed
per-stream, not globally across streams — a UI
reconstructing "what happened" from multiple streams could
theoretically interleave events slightly differently than the
authoritative Postgres record.
Mitigation already in place: Postgres
remains the single source of truth for anything
that matters financially (Section 8); Redis
Streams is explicitly a best-effort fan-out layer,
and the UI should treat Postgres-backed
REST endpoints as authoritative for
reconciliation, using the WS stream only for
low-latency "what's happening now" display.
6  The Beta-Bernoulli confidence tracker (addendum design)
treats each closed trade as independent, which understates
risk for strategies whose losses are correlated (e.g., multiple
trend-following strategies all losing together in the same
Open — recommend for v1.1: add a
correlation-aware exposure check to the Risk
Manager (Section 8.1) that looks at realized
correlation between concurrently-held
Tango — Final Architecture & Build Specification v1.0 | Page 29 of 32

choppy period) — a portfolio of "independently confident"
strategies can still have concentrated, correlated real risk.
positions' returns, not just position count,
before approving a new signal.
7  $0-budget infrastructure (Oracle Cloud Free Tier
specifically) is subject to the provider's own terms changing
— "free forever" claims from cloud providers have
historically not always stayed that way industry-wide.
Mitigation: the modular-monolith design
(Section 3) means migrating to a different free-
tier or low-cost provider is a redeployment, not
a redesign, specifically because nothing in the
architecture is Oracle-specific — worth
confirming this remains true as the system is
actually built.
8  No regulatory/compliance analysis is included anywhere in
this document — algorithmic trading, especially of futures/
margin instruments, is regulated differently across
jurisdictions, and this document is silent on licensing, tax
reporting, and reporting obligations.
Explicitly out of scope for this document —
this is a software architecture specification, not
legal guidance, and jurisdiction-specific
compliance should be reviewed independently
before live deployment. Flagged here rather
than silently omitted.
9  Section 12's profit framework is only as good as the walk-
forward/Monte Carlo process feeding it — if that process is
implemented loosely (e.g., insufficient OOS window count,
resampling that doesn't preserve real trade-sequence
autocorrelation), the P5/P95 bands themselves can be
falsely narrow, giving false confidence.
Mitigation: Section 11.8's go-live checklist
requires operator review of the Monte Carlo
bands specifically (not just a pass/fail gate),
and the walk-forward OOS gap threshold
should be set conservatively and revisited
empirically once real strategies are validated,
not left at an arbitrary default indefinitely.
Tango — Final Architecture & Build Specification v1.0 | Page 30 of 32

- Future Improvements — v2 and Beyond
FeatureVersionNotes
Yahoo Finance + FRED
adapters (re-added)
v2As opt-in MarketDataSource implementations once the core loop is
proven; FRED must use ALFRED point-in-time endpoints from day one
this time
TradingView webhook
receiver
v2Authenticated inbound signal source, mapped to SignalEvent
Hardened strategy sandbox
(microVM-level isolation)
v2Prerequisite before any multi-tenant/public strategy marketplace
Correlation-aware portfolio
risk checks
v1.1See Section 13, item 6
Off-machine automated
backups
v1.1See Section 13, item 1
Options-based / volatility
strategies
v2New archetype alongside trend/mean-reversion/MM/arbitrage
Multi-exchange execution
(Coinbase, Kraken, etc.)
v2ExchangeAdapter Protocol already designed for this — additive, not a
redesign
On-chain / DEX data and
execution
v3Requires a Gateway-equivalent layer (deliberately excluded from v1,
per earlier design discussion)
Proton Mail notification
channel
v2Contingent on a paid Proton plan being available to the operator
(Section 8 of the addendum discussion)
Multi-user / SaaS
deployment
v3Requires real multi-tenancy, auth hardening, and the sandbox
hardening above as prerequisites
Pine Script strategy exportv3Scoped as a materially larger, strategy-type-limited project (Section 12
of the addendum discussion)
## Transformer/deep-learning
signal models
v2Plugs in as another Evaluator/ML-backed strategy, per the existing
pluggable ML integration design
Tango — Final Architecture & Build Specification v1.0 | Page 31 of 32

## 15. Appendix — Quick Reference
15.1 Companion Source Files (produced during design, required for build)
core_models.py — data models & interfaces
strategy_engine.py — StrategyManager, RegimeDetector, SignalCombiner
pmm_adapter.py — Hummingbot PMM reference strategy
backtest_engine.py — SimulatedClock, HistoricalReplaySource, SimulatedBroker
## 15.2 Glossary
TermMeaning
RegimeClassified current market condition (trending up/down, ranging, high/low volatility)
Reading BThe adopted (safe) capital-recovery design: reduce size after loss, require earned recovery,
never escalate stake
Shadow tradingA strategy generates real signals that are logged but not acted upon — validation without
capital risk
## Walk-forward
validation
Rolling train/out-of-sample backtest windows, rolled forward through history, to detect
overfitting
OOS gapPerformance difference between in-sample and out-of-sample backtest windows
End of document. This specification consolidates all architecture, interface, database, API, UI, testing, and risk decisions made
through the full Tango design process, with Yahoo Finance, FRED, and the TradingView webhook removed per final scope, and the
Reading B capital-allocation design adopted as permanent.
## •
## •
## •
## •
Tango — Final Architecture & Build Specification v1.0 | Page 32 of 32