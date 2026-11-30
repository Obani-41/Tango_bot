# Skill Specification: Stockbee EP Daily (`stockbee-ep-daily`)
## Stockbee EP日次確認 (Episodic Pivot Daily)

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `stockbee-ep-daily` | Canonical identifier |
| **Display Name** | Stockbee EP Daily | Japanese: Stockbee EP日次確認 |
| **Cadence** | Daily | Pre-market, intraday, or post-close on earnings/news-heavy sessions (~40 min) |
| **Target Audience** | Part-Time Swing Traders, Growth Investors | Momentum traders specializing in transformative corporate catalysts |
| **Difficulty Level** | Advanced | Multi-gate catalyst verification, technical close quality, discipline checks |
| **API Profile** | `mixed` | Real-time market data, earnings news wires, local discipline gates |
| **Journal Destination** | `trader-memory-core` | Formal `IDEA` / `ENTRY_READY` registration and watchlist logging |

---

## 2. Objective, Catalyst Taxonomy & Hard Boundaries

### When to Run
- **Timing:** On heavy earnings announcement days, major macroeconomic or regulatory release days, or ad hoc when a game-changing catalyst hits a watchlist stock.
- **Prerequisite:** Market regime exposure gate (`market-regime-daily`) **must allow new risk** (`exposure_decision != cash-priority`).
- **Core Mission:**
  1. Identify Day 1 **Episodic Pivots (EP)** — structural shifts in fundamentals accompanied by massive institutional volume and explosive gap moves.
  2. Triangulate candidates into 3 actionable buckets:
     - **`ACTIONABLE_DAY1`**: High-quality catalyst, clean chart consolidation, tight stop distance, sized for same-day entry.
     - **`DELAYED_EP_WATCH`**: Transformative catalyst but extended intraday; monitor for a 3-5 day high-tight flag or pullback to the EP-day low.
     - **`PEAD_HANDOFF`**: Massive earnings surprise with high institutional accumulation; hand off to Post-Earnings Announcement Drift (PEAD) multi-week swing monitoring.

### When NOT to Run & Negative Operational Boundaries (`when_not_to_run`)
1. **Never Run as a Blind Mechanical Screener**: An Episodic Pivot **requires an authentic, game-changing fundamental catalyst** (earnings explosion, unexpected guidance raise, FDA drug clearance, major contract). Price movement without a catalyst is NOT an EP.
2. **Account Drawdown Circuit Breaker Is Absolute**: If the account circuit breaker (`drawdown-circuit-breaker`) emits anything other than `TRADING_ALLOWED`, stop immediately.
3. **Analyst Upgrades / Story Headlines $\ne$ True EPs**: Treat broker price target increases, buyout rumors, and fluff press releases as low quality unless accompanied by undeniable, record-breaking volume (>500% 50-day average).
4. **Pre-Trade Discipline Gate Requirement**: No manual broker order may be entered without an explicit `GO` decision from Step 9 (`pre-trade-discipline-gate`).
5. **No Automatic Execution**: Every trade is manually sized and entered by the operator.

---

## 3. Skill Dependency Architecture

```
                             [stockbee-ep-daily]
                                      │
     ┌────────────────────────────────┼────────────────────────────────┐
     ▼                                ▼                                ▼
[drawdown-circuit-breaker] [stockbee-ep-analyzer]             [technical-analyst]
     │                                │                                │
     ▼                                ▼                                ▼
[position-sizer]          [pre-trade-discipline-gate]        [trader-memory-core]
```

---

## 4. 9-Step Execution Pipeline & Decision Gates

```
  +-----------------------------------------------------------------------------------------+
  | Step 1: Check Account Circuit Breaker (drawdown-circuit-breaker)                        |
  | Produces: [circuit_breaker_decision]                                                    |
  | [GATE 1]: Is circuit breaker clear (TRADING_ALLOWED)? If HALTED, terminate immediately!|
  +-------------------------------------------+---------------------------------------------+
                                              │
                 +----------------------------+----------------------------+
                 │                                                         │
                 ▼                                                         ▼
  +-----------------------------------------+   +-------------------------------------------+
  | Step 2: Earnings Scan [OPTIONAL]        |   | Step 3: Momentum Burst Scan [OPTIONAL]    |
  | Skill: earnings-trade-analyzer          |   | Skill: stockbee-momentum-burst-screener   |
  | Produces: [earnings_candidates]         |   | Produces: [momentum_burst_candidates]     |
  +-----------------------------------------+   +-------------------------------------------+
                 │                                                         │
                 └────────────────────────────┬────────────────────────────┘
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 4: Analyze Day 1 Episodic Pivot Candidates (stockbee-episodic-pivot-analyzer)      |
  | Consumes: [earnings_candidates], [momentum_burst_candidates]                             |
  | Produces: [episodic_pivot_candidates], [pead_handoff_candidates], [delayed_ep_watchlist]|
  |                                                                                         |
  | [GATE 2 — Catalyst Authenticity & Bucket Triangulation]:                               |
  | • Is there a true, game-changing fundamental catalyst?                                  |
  | • Classify into ACTIONABLE_DAY1, DELAYED_EP_WATCH, or PEAD_HANDOFF.                     |
  | • REJECT headline-only noise, low-volume blips, and unverified rumors.                  |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 5: Validate EP Chart Quality (technical-analyst)                                   |
  | Consumes: [episodic_pivot_candidates]                                                   |
  | Produces: [validated_ep_setups]                                                         |
  |                                                                                         |
  | [GATE 3 — Technical Quality & Stop Viability]:                                          |
  | • Close quality: Did the stock close near session highs (>75% range)?                   |
  | • Volume: Relative volume > 300%-500%?                                                  |
  | • Stop distance: Is the distance to the EP-day low realistically sizeable?              |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 6: Calculate EP Position Size (position-sizer)                                     |
  | Consumes: [validated_ep_setups]                                                         |
  | Produces: [ep_position_sizing] (Enforces account risk % and maximum loss per trade)     |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 7: Build Optional EP Trade Plan [OPTIONAL] (breakout-trade-planner)                |
  | Consumes: [validated_ep_setups], [ep_position_sizing]                                   |
  | Produces: [ep_trade_plan] (Entry triggers, initial stop, scale-out targets)             |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 8: Register EP Thesis or Watchlist Entry (trader-memory-core)                       |
  | Consumes: [validated_ep_setups], [ep_position_sizing], [ep_trade_plan]                   |
  | Produces: [ep_journal_entry]                                                            |
  |                                                                                         |
  | [GATE 4 — Thesis Allocation & Triage]:                                                  |
  | • Active Thesis: For ACTIONABLE_DAY1 names passing sizing.                              |
  | • Watchlist Entry: For DELAYED_EP and PEAD handoffs.                                    |
  | • Dropped: Names with excessive stop distance or adverse sector winds.                  |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 9: Run EP Manual Execution Discipline Gate (pre-trade-discipline-gate)             |
  | Consumes: [circuit_breaker_decision], [ep_journal_entry], [ep_position_sizing],         |
  |           [ep_trade_plan], [approved_rules_ledger] (Optional)                           |
  | Produces: [pre_trade_discipline_decision]                                               |
  |                                                                                         |
  | [GATE 5 — FINAL PRE-TRADE GO/NO-GO SIGN-OFF]:                                           |
  | • Confirms: (1) Written trade plan exists; (2) Predefined stop at EP low;               |
  |   (3) Position sizing <= risk cap; (4) Recent loss streak circuit clear;                |
  |   (5) Market regime allows risk.                                                        |
  | • MUST BE 'GO' BEFORE ANY MANUAL BROKER ORDER IS SUBMITTED.                             |
  +-----------------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog

| Artifact ID | Step | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `circuit_breaker_decision` | Step 1 | **Yes** | Step 9 | Account-level trading permission (`TRADING_ALLOWED` vs `HALTED`). |
| `earnings_candidates` | Step 2 | No | Step 4 | Earnings surprise scan results. |
| `momentum_burst_candidates` | Step 3 | No | Step 4 | Extreme relative volume and momentum scan results. |
| `episodic_pivot_candidates` | Step 4 | **Yes** | Step 5 | Fundamental EP candidates classified by quality. |
| `pead_handoff_candidates` | Step 4 | No | `swing-opportunity-daily` | Candidates routed to multi-week drift monitoring. |
| `delayed_ep_watchlist` | Step 4 | No | Step 8 | Overextended EPs monitored for pullbacks to Day 1 lows. |
| `validated_ep_setups` | Step 5 | **Yes** | Steps 6, 7, 8 | Technically confirmed setups with viable risk-to-low ratios. |
| `ep_position_sizing` | Step 6 | **Yes** | Steps 7, 8, 9 | Dollar risk, share count, and position allocation. |
| `ep_trade_plan` | Step 7 | No | Steps 8, 9 | Formal execution roadmap (entry, stop, targets). |
| `ep_journal_entry` | Step 8 | **Yes** | Step 9, `trade-memory-loop` | Registered `IDEA` / `ENTRY_READY` entry in `trader-memory-core`. |
| `pre_trade_discipline_decision` | Step 9 | **Yes** | Broker Order Gate | Final human sign-off (`GO` / `NO_GO`) enforcing discipline rules. |

---

## 6. Critical Review Principles & Anti-Footguns

1. **Catalyst Truth Verification**: The automated screener only surfaces numbers and headlines. The operator must **manually read the press release/10-Q** to confirm the catalyst is a true structural inflection, not a one-time accounting gain or legal settlement.
2. **Never Chase Overextended Day 1 Moves**: If a stock opened +30% and is already up +60% intraday, the stop to the EP low is too wide to size responsibly. **Route to `delayed_ep_watchlist` or `pead_handoff_candidates`** rather than FOMO-chasing.
3. **EP-Day Low is the Invalidation Point**: The low of the EP day represents institutional accumulation defense. A breach of that low invalidates the institutional thesis. If that stop distance is >8-10%, share size must be drastically reduced or the trade passed.
4. **Discipline Gate is Non-Bypassable**: An order cannot be placed simply because a stock looks amazing on Twitter or has high scores. Step 9 (`pre-trade-discipline-gate`) must be explicitly evaluated and confirmed as `GO`.
