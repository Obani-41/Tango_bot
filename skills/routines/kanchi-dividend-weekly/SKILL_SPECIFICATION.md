# Skill Specification: Kanchi Dividend Weekly (`kanchi-dividend-weekly`)
## Kanchi式配当銘柄の週次選定

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `kanchi-dividend-weekly` | Canonical identifier |
| **Display Name** | Kanchi Dividend Weekly | Japanese: Kanchi式配当銘柄の週次選定 |
| **Cadence** | Weekly | Executed weekly to source and underwrite new dividend ideas |
| **Estimated Duration** | 60 minutes | Deep-dive fundamental underwriting and thesis registration |
| **Target Audience** | Long-Term Investors, Dividend Investors | Focus on durable dividends, safety, and valuation discipline |
| **Difficulty Level** | Intermediate | Requires 5-step fundamental underwriting and decision gates |
| **API Profile** | `mixed` | Screener APIs, Brokerage read-only, local thesis store |
| **Journal Destination** | `trader-memory-core` | Formal `IDEA` thesis registration via `thesis_store` |

---

## 2. Objective, Scope & Negative Boundaries

### When to Run
- **Objective:** Source and underwrite **new** US-listed dividend candidates using Kanchi's 5-step methodology:
  1. Screen for high yield and quality dividend growers.
  2. Deep-dive the strongest names against quality, payout safety, and balance sheet tests.
  3. Formulate an actionable one-page stock memo.
  4. Register a fully-documented, auditable `IDEA` candidate thesis before entering any position.
- **Scope Limit:** **v1 strictly covers US-listed dividend stocks only.**

### When NOT to Run
- **Non-US Equities:** Not for Japanese stocks or other non-US-listed equities in v1.
- **Not a Signal / Not Guaranteed Alpha:** This routine is a disciplined candidate-sourcing and underwriting framework, **not** an automated buy signal or trading claim.
- **Not for Existing Portfolio Maintenance:** Maintaining existing holdings is strictly handled by `core-portfolio-weekly`. This workflow is exclusively for discovering and underwriting **NEW** candidates.
- **No Automated Execution:** No order is ever placed automatically. Every single buy must be manually placed by the operator at the broker.

---

## 3. Skill Dependency & Prerequisite Architecture

```
                       [kanchi-dividend-weekly]
                                   │
      ┌────────────────────────────┼────────────────────────────┐
      ▼                            ▼                            ▼
[Required Skills]         [Optional Skills]          [Prerequisite Workflow]
 ├── kanchi-dividend-sop   ├── value-dividend-screener  └── core-portfolio-weekly
 └── trader-memory-core    ├── dividend-growth-             (holdings_snapshot)
                               pullback-screener
                           ├── kanchi-dividend-us-
                               tax-accounting
                           └── kanchi-dividend-
                               review-monitor
```

---

## 4. End-to-End Workflow & Decision Gates

```
  +---------------------------------------------------------------------------------------+
  | Step 1: Screen for High-Yield Candidates [OPTIONAL]                                   |
  | Skill: value-dividend-screener                                                        |
  | Produces: [high_yield_candidates]                                                     |
  +-------------------------------------------+-------------------------------------------+
                                              |
  +-------------------------------------------+-------------------------------------------+
  | Step 2: Screen for Dividend-Growth Pullbacks [OPTIONAL]                               |
  | Skill: dividend-growth-pullback-screener (uses screen_dividend_growth_rsi.py)           |
  | Produces: [pullback_candidates]                                                       |
  +-------------------------------------------+-------------------------------------------+
                                              |
                                              v
  +---------------------------------------------------------------------------------------+
  | Step 3: Run the Kanchi 5-Step Underwriting (REQUIRED CORE)                            |
  | Skill: kanchi-dividend-sop                                                            |
  | Consumes: [high_yield_candidates], [pullback_candidates] (or manual ticker input)      |
  | Produces: [kanchi_candidates], [stock_memo]                                           |
  |                                                                                       |
  | [DECISION GATE 1 — Kanchi Underwriting Verdict]:                                      |
  | • Actionable tiers: CLEAN-PASS / PASS-CAUTION / CONDITIONAL-PASS                      |
  | • FAIL-CLOSED STOP: HOLD-REVIEW, STEP1-RECHECK, or FAIL terminates the candidate here!|
  |   (Does NOT proceed to sizing, tax review, or thesis registration).                   |
  +-------------------------------------------+-------------------------------------------+
                                              |
                       +----------------------+----------------------+
                       │                                             │
                       ▼                                             ▼
  +-------------------------------------------+ +-----------------------------------------+
  | Step 4: Check US Tax / Account [OPTIONAL] | | Step 5: Check Existing-Holding [OPTIONAL] |
  | Skill: kanchi-dividend-us-tax-accounting  | | Skill: kanchi-dividend-review-monitor   |
  | Consumes: [tax_holdings_input]            | | Consumes: [review_monitor_input]        |
  | Produces: [account_location_advice]       | | Produces: [review_queue]                |
  | (Advisory: IRA vs Taxable account rules)  | | (Skip if new, not-yet-held name)        |
  +-------------------------------------------+ +-----------------------------------------+
                       │                                             │
                       +----------------------+----------------------+
                                              |
                                              v
  +---------------------------------------------------------------------------------------+
  | Step 6: Register the Candidate Thesis (REQUIRED CONCLUSION)                           |
  | Skill: trader-memory-core                                                             |
  | Consumes: [kanchi_candidates], [stock_memo], [account_location_advice], [review_queue] |
  | Produces: [thesis_record]                                                             |
  |                                                                                       |
  | [DECISION GATE 2 — Formal Audit Linking & State Control]:                             |
  | • Ingest kanchi_candidates verdict as an IDEA thesis.                                 |
  | • CRITICAL REQUIREMENT: Call thesis_store.link_report(state_dir, thesis_id,           |
  |   "kanchi-dividend-sop", <memo_path>, date) to attach the written stock_memo file.    |
  | • Verify: No blockers, position sizing within limits, sector concentration, and      |
  |   tranche accumulation plan.                                                          |
  | • LIFECYCLE RULE: Never transition thesis to ACTIVE until an actual broker fill happens|
  |   (The thesis remains in IDEA / ENTRY_READY state at the conclusion of this routine).  |
  +---------------------------------------------------------------------------------------+
```

---

## 5. Manual Inputs & Artifact Catalog

### Manual Inputs
1. **`tax_holdings_input`** (Step 4, Optional):
   - JSON containing `holdings[]`.
   - For new candidates, specify hypothetical intended account (e.g. Taxable vs Traditional IRA vs Roth IRA) and leave `hold_days_in_window` absent so status remains `assumption-required` rather than falsely verified.
2. **`review_monitor_input`** (Step 5, Optional):
   - Normalized existing-holding JSON containing verified dividend history and risk evidence.
   - For a brand new candidate not yet held, skip Step 5 rather than fabricating monitoring data.

### Artifacts Catalog
| Artifact ID | Produced By | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `high_yield_candidates` | Step 1 | No | Step 3 | Output from value dividend screener |
| `pullback_candidates` | Step 2 | No | Step 3 | RSI-oversold dividend growth stocks (`screen_dividend_growth_rsi.py`) |
| `kanchi_candidates` | Step 3 | **Yes** | Step 6 | Structured underwriting results with overall verdict |
| `stock_memo` | Step 3 | **Yes** | Step 6 | Hand-written one-page stock note (`references/stock-note-template.md`) |
| `account_location_advice` | Step 4 | No | Step 6 | Tax-efficient account placement guidance |
| `review_queue` | Step 5 | No | Step 6 | Review monitor triggers / holding flags |
| `thesis_record` | Step 6 | **Yes** | `trade-memory-loop`, `monthly-performance-review` | Formal auditable `IDEA` record in `trader-memory-core` |

---

## 6. Critical Operational Protocols & Anti-Footguns

1. **Strict Fail-Closed Gate**: If Kanchi underwriting yields `HOLD-REVIEW`, `STEP1-RECHECK`, or `FAIL`, the candidate is immediately dropped. Never proceed to sizing or thesis registration for failed candidates.
2. **Explicit Report Linking**: The stock memo is not embedded in JSON. It **must** be saved to disk and explicitly linked via:
   ```python
   thesis_store.link_report(state_dir, thesis_id, "kanchi-dividend-sop", memo_path, date)
   ```
3. **No Automatic Lifecycle Advancement**: The thesis stays in `IDEA` or `ENTRY_READY`. It must never transition to `ACTIVE` until an actual executed fill is logged.
4. **Screener Command Guard**: For dividend growth pullbacks, always invoke `screen_dividend_growth_rsi.py` (do not reference `screen_dividend_growth.py` which does not exist).
5. **Separation of Concerns**: Existing portfolio holding health is maintained in `core-portfolio-weekly`; `kanchi-dividend-weekly` is strictly for new candidate sourcing and underwriting.
