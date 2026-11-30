# Skill Specification: Swing Opportunity Daily (`swing-opportunity-daily`)
## スイング取引機会の日次確認

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `swing-opportunity-daily` | Canonical identifier |
| **Display Name** | Swing Opportunity Daily | Japanese: スイング取引機会の日次確認 |
| **Cadence** | Daily | Pre-market or post-close swing setup identification (~40 min) |
| **Target Audience** | Part-Time Swing Traders | Structured swing setup screening, weekly chart validation, and sizing |
| **Difficulty Level** | Intermediate | Multi-screener aggregation, weekly chart review, risk-gated execution |
| **API Profile** | `fmp-required` | Financial Modeling Prep API required for screening, fundamentals & bars |
| **Journal Destination** | `trader-memory-core` | Formal candidate thesis registration and pre-trade discipline logs |
| **Prerequisite** | `market-regime-daily` | Must produce a non-restrictive `exposure_decision` before starting |

---

## 2. Objective, Prerequisites & Negative Boundaries

### Objective & Philosophy
The **Swing Opportunity Daily** routine provides an end-to-end disciplined daily workflow for swing traders. It aggregates multiple proven screening methodologies (Minervini VCP, Stockbee Momentum Burst, Stockbee Exhaustion Hammer, O'Neil CANSLIM, and Theme cross-checks), filters them through higher-timeframe weekly chart validation, sizes positions according to account heat, registers structured theses, and enforces a strict pre-trade discipline gate before any broker order can be placed.

### Mandatory Workflow Prerequisites
- **Upstream Dependency:** `market-regime-daily` (`exposure_decision`).
- **Gating Rule:** New swing trade risk requires a favorable, non-restrictive market environment. If the latest `market-regime-daily` output is **`cash-priority`** or **`restrictive`**, this workflow is **immediately skipped / aborted**. Traders must not initiate new swing breakouts into hostile macro regimes.

### Hard Negative Boundaries (`when_not_to_run`)
1. **Never Bypass Regime Gate:** Never run as an isolated standalone screener when market regime is restrictive or unverified.
2. **Never Trade on Daily Screener Output Alone:** A stock appearing on a daily screener is merely a candidate; it must pass Step 7's manual weekly chart review (Stage 2 uptrend, clean base, risk distance).
3. **No Auto-Execution:** The routine prepares trade plans and validates execution readiness; all broker orders are entered manually by the trader.
4. **No Unplanned Trades:** Every executed trade must have a prior written thesis, fixed stop loss, and position size recorded in `trader-memory-core`.

---

## 3. Skill Dependency Architecture & Data Flow

```
                      [swing-opportunity-daily]
                                 │
      ┌──────────────────────────┴──────────────────────────┐
      ▼                                                     ▼
[Required Skills]                                   [Optional Skills]
 ├── vcp-screener                                    ├── stockbee-momentum-burst-screener
 ├── drawdown-circuit-breaker                        ├── stockbee-exhaustion-hammer-screener
 ├── technical-analyst                               ├── canslim-screener
 ├── position-sizer                                  ├── breakout-trade-planner
 ├── trader-memory-core                              └── theme-detector
 └── pre-trade-discipline-gate
```

### Full 11-Step Pipeline Architecture

```
  [market-regime-daily: exposure_decision]
               │ (Non-Restrictive / Favorable)
               ▼
  +-----------------------------------------------------------------------------------------+
  | Step 1: Check Account Circuit Breaker                                                   |
  | Skill: drawdown-circuit-breaker                                                         |
  | Produces: [circuit_breaker_decision]                                                    |
  | [GATE 1]: Is breaker TRADING_ALLOWED? If HALTED / COOLDOWN -> ABORT.                     |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Candidate Generation Phase (Parallel Screeners):                                        |
  | • Step 2: Run VCP screener (vcp-screener) -> [vcp_candidates] (Required)                |
  | • Step 3: Run MB screener (stockbee-momentum-burst) -> [momentum_burst_candidates] (Opt)  |
  | • Step 4: Run EH screener (stockbee-exhaustion-hammer) -> [exhaustion_hammer_cand] (Opt)   |
  | • Step 5: Run CANSLIM screener (canslim-screener) -> [canslim_candidates] (Opt)         |
  | • Step 6: Theme detection cross-check (theme-detector) -> [theme_candidates] (Opt)       |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 7: Validate Setups on Weekly Chart                                                 |
  | Skill: technical-analyst                                                                |
  | Consumes: All candidate artifacts from Steps 2-6                                        |
  | Produces: [validated_setups]                                                            |
  | [GATE 2]: Stage 2 uptrend, tight consolidation base, acceptable risk to stop?          |
  |           Reject unclear or overextended charts.                                        |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 8: Calculate Position Size                                                         |
  | Skill: position-sizer                                                                   |
  | Consumes: [validated_setups]                                                            |
  | Produces: [position_sizing]                                                             |
  | Action: Sizing based on risk budget per trade ($R) and total portfolio heat.           |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 9: Build Entry Plan [OPTIONAL]                                                     |
  | Skill: breakout-trade-planner                                                           |
  | Consumes: [validated_setups], [position_sizing]                                         |
  | Produces: [trade_plans]                                                                 |
  | Action: Formulates entry trigger, stop price, and profit scaling targets.               |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 10: Register Thesis in Journal                                                     |
  | Skill: trader-memory-core                                                               |
  | Consumes: [position_sizing], [trade_plans]                                              |
  | Produces: [candidate_journal_entry]                                                     |
  | [GATE 3]: Confirm trade risk matches sizer output and portfolio heat is in budget.      |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 11: Run Manual Execution Discipline Gate                                           |
  | Skill: pre-trade-discipline-gate                                                        |
  | Consumes: [candidate_journal_entry], [position_sizing], [trade_plans],                  |
  |           [circuit_breaker_decision] (+ optional approved_rules_ledger)                  |
  | Produces: [pre_trade_discipline_decision]                                               |
  | [GATE 4]: Final GO / NO-GO verdict before manual broker order entry.                    |
  +-----------------------------------------------------------------------------------------+
```

---

## 4. Step-by-Step Execution Pipeline & Decision Gates

### Step 1: Check Account Circuit Breaker
- **Skill:** `drawdown-circuit-breaker`
- **Output:** `circuit_breaker_decision`
- **Decision Gate 1:**
  - *Question:* Is the account circuit breaker clear (`TRADING_ALLOWED`) for new trade risk today?
  - *Action:* If `TRADING_HALTED` or `DRAWDOWN_DEFENSIVE`, stop immediately. No new orders may be planned.

### Steps 2–6: Multi-Screener Candidate Generation
- **Step 2 (Required):** `vcp-screener` scans for Mark Minervini Volatility Contraction Patterns (successive contracting pullbacks with declining volume into tight pivots).
- **Step 3 (Optional):** `stockbee-momentum-burst-screener` scans for clean range-expansion bars ($+4\%$ to $+10\%+$ on $2\times-3\times$ volume).
- **Step 4 (Optional):** `stockbee-exhaustion-hammer-screener` scans for reversal hammers at key support levels (10/20 EMA or multi-week base lows).
- **Step 5 (Optional):** `canslim-screener` screens for high EPS/sales growth, institutional sponsorship, and cup-with-handle / high-tight-flag bases.
- **Step 6 (Optional):** `theme-detector` checks sector and thematic momentum clusters (e.g., semiconductor capital equipment, nuclear energy, defense).

### Step 7: Validate Setups on Weekly Chart
- **Skill:** `technical-analyst`
- **Consumes:** All screener candidate lists.
- **Decision Gate 2 (Weekly Chart Quality Gate):**
  - *Question:* Which candidates have a clean weekly setup (Stage 2 uptrend, tight base, or Stockbee-style range expansion from a controlled base) and pass the manual chart review? For exhaustion hammers, confirm the pullback is not thesis-breaking and risk to the day low is acceptable. Reject candidates that don't pass.
  - *Validation Criteria:*
    1. Weekly moving averages: 10-week and 30-week (or 50-day and 200-day) sloping upward.
    2. Consolidation structure: Minimum 2-3 weeks of orderly consolidation without wide, erratic churning.
    3. Overhead supply: Absence of heavy overhead resistance clusters immediately above the breakout pivot.
    4. For exhaustion hammers: The pullback must not be caused by structural damage (e.g., FDA rejection, accounting restatements, catastrophic guidance cut).

### Step 8: Calculate Position Size
- **Skill:** `position-sizer`
- **Consumes:** `validated_setups`
- **Calculation Formula:**
  $$\text{Shares} = \frac{\text{Account Capital} \times \text{Risk Per Trade \%}}{\text{Entry Trigger} - \text{Stop Loss}}$$
  $$\text{Portfolio Heat Check: } \sum R_{\text{open}} + R_{\text{new}} \le R_{\text{max\_budget}}$$

### Step 9: Build Entry Plan [Optional]
- **Skill:** `breakout-trade-planner`
- **Produces:** `trade_plans` specifying entry order type (Stop-Limit or Limit), initial hard stop price, first trim price target (e.g., $+2R$ for partial profit), and trail method (e.g., break of previous day low or 10 EMA close).

### Step 10: Register Thesis in Journal
- **Skill:** `trader-memory-core`
- **Produces:** `candidate_journal_entry`
- **Decision Gate 3 (Thesis & Portfolio Heat Verification):**
  - *Question:* For each candidate that survived validation, register the thesis with entry / stop / target. Confirm risk per trade matches position-sizer output and total portfolio heat is within budget.

### Step 11: Run Manual Execution Discipline Gate
- **Skill:** `pre-trade-discipline-gate`
- **Consumes:** `candidate_journal_entry`, `position_sizing`, `trade_plans`, `circuit_breaker_decision` (+ optional `approved_rules_ledger`).
- **Decision Gate 4 (Pre-Trade Discipline Checklist):**
  - *Question:* Before placing any manual broker order, does each actionable candidate pass the written-plan, predefined-stop, position-size, recent-loss, market-regime, and circuit-breaker discipline checks?
  - *Verdict:* Only candidates with a definitive **`GO`** are cleared for manual broker entry. Any `NO-GO` or rule violation blocks the trade.

---

## 5. Artifacts Catalog & Data Contracts

| Artifact ID | Produced By | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `circuit_breaker_decision` | Step 1 | **Yes** | Step 11 | Status of account drawdown limit (`TRADING_ALLOWED` vs `HALTED`). |
| `vcp_candidates` | Step 2 | **Yes** | Step 7 | Tickers exhibiting Minervini volatility contraction patterns. |
| `momentum_burst_candidates` | Step 3 | No | Step 7 | Tickers printing Stockbee momentum burst range expansions. |
| `exhaustion_hammer_candidates`| Step 4 | No | Step 7 | Tickers displaying bottoming/pullback exhaustion hammers at support. |
| `canslim_candidates` | Step 5 | No | Step 7 | CANSLIM growth candidates with technical bases. |
| `theme_candidates` | Step 6 | No | Step 7 | Thematic/sector cluster tags for candidates. |
| `validated_setups` | Step 7 | **Yes** | Step 8, Step 9 | Filtered list of candidates passing higher-timeframe weekly chart review. |
| `position_sizing` | Step 8 | **Yes** | Step 9, Step 10, 11 | Calculated share quantities, risk dollar amounts, and stop distances. |
| `trade_plans` | Step 9 | No | Step 10, Step 11, `trade-memory-loop` | Concrete entry, stop, target, and trailing rules. |
| `candidate_journal_entry` | Step 10 | **Yes** | Step 11, `trade-memory-loop` | Formal thesis card logged into `trader-memory-core`. |
| `pre_trade_discipline_decision`| Step 11| **Yes** | Broker Execution | Final clearance checklist (`GO` / `NO-GO`) with audit trail. |

---

## 6. Critical Review Principles & Anti-Footguns

1. **Regime Overrides Individual Setups:**
   - Even a 10-out-of-10 textbook VCP setup has a low win rate when the broad market is under distribution or in a cash-priority regime. If `market-regime-daily` flags `cash-priority`, stand aside completely.
2. **Weekly Chart Dominance:**
   - Daily pivots that appear tight can be disastrously overextended or trapped in Stage 4 downtrends when viewed on a weekly chart. Never buy a daily breakout if the weekly chart is below a declining 30-week moving average.
3. **Exhaustion Hammer Caveats:**
   - Exhaustion hammers on strong volume can signal institutional accumulation—or falling knives on catastrophic news. Always confirm the reason for the pullback; reject any setup caused by fraudulent accounting, surprise FDA rejections, or toxic share offerings.
4. **Portfolio Heat Discipline:**
   - Never allow individual trade enthusiasm to violate total account heat budget (typically max 4R to 6R cumulative open risk).
5. **Manual Discipline Gate is Absolute:**
   - The pre-trade discipline gate exists to prevent impulse trading and FOMO. If `pre_trade_discipline_decision` yields `NO-GO`, no broker order may be entered regardless of intraday price movement.
