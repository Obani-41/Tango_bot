# Skill Specification: Core Portfolio Weekly (`core-portfolio-weekly`)
## コア・ポートフォリオ週次レビュー

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `core-portfolio-weekly` | Canonical identifier |
| **Display Name** | Core Portfolio Weekly | Japanese: コア・ポートフォリオ週次レビュー |
| **Cadence** | Weekly | Executed on weekends (Saturday / Sunday) before market open |
| **Estimated Duration** | 60 minutes | Thorough weekly review, reconciliation, and planning |
| **Target Audience** | Long-Term Investors, Dividend Investors | Low-turnover, wealth accumulation, cash flow focus |
| **Difficulty Level** | Beginner | Standardized gated checklist |
| **API Profile** | `alpaca-required` | Alpaca Broker API or verified external CSV snapshot |
| **Journal Destination** | `trader-memory-core` | Permanent historical record and memory retention |

---

## 2. When to Run vs. When NOT to Run

### When to Run
- **Timing:** Once per week, typically on Saturday or Sunday before the upcoming market week begins.
- **Objective:** Review long-term equity/ETF holdings, monitor dividend sustainability, check sector/single-name concentration, and plan disciplined rebalancing.

### When NOT to Run
- **Anti-Pattern Warning:** **Do NOT run as a daily routine.**
- **Rationale:** High-frequency churn and daily turnover destroy the long-term compounding edge, generate unnecessary transaction friction and taxable events, and violate the long-term investment framing of this routine.

---

## 3. Skill Dependency Matrix

```
                          [core-portfolio-weekly]
                                     |
         +---------------------------+---------------------------+
         |                                                       |
 [Required Skills]                                       [Optional Skills]
  ├── portfolio-manager                                   ├── kanchi-dividend-review-monitor
  └── trader-memory-core                                  ├── value-dividend-screener
                                                          └── kanchi-dividend-us-tax-accounting
```

---

## 4. Execution Workflow & Artifact Pipeline

```
  +-----------------------------------------------------------------------------------+
  | Step 1: Fetch Holdings Snapshot                                                   |
  | Skill: portfolio-manager                                                          |
  | Produces: [holdings_snapshot] (Required)                                          |
  | Downstream Hints: monthly-performance-review                                      |
  +-----------------------------------------+-----------------------------------------+
                                            |
                                            v
  +-----------------------------------------------------------------------------------+
  | Step 2: Review Allocation and Concentration                                        |
  | Skill: portfolio-manager                                                          |
  | Consumes: [holdings_snapshot]                                                     |
  | Produces: [allocation_report] (Required)                                          |
  |                                                                                   |
  | [DECISION GATE 1]:                                                                |
  | 1. Execute portfolio-manager/scripts/reconcile_positions.py                       |
  | 2. Compare broker holdings vs ACTIVE/PARTIALLY_CLOSED memory snapshots            |
  | 3. Retain JSON and Markdown reconciliation_report                                 |
  | 4. CRITICAL GATE: Stop if can_continue == false or completeness/freshness failure |
  | 5. If verified: Check sector & single-stock weights vs target allocation bands   |
  +-----------------------------------------+-----------------------------------------+
                                            |
                                            v
  +-----------------------------------------------------------------------------------+
  | Step 3: Check Dividend Health (T1-T5 Anomaly Check) [OPTIONAL]                   |
  | Skill: kanchi-dividend-review-monitor                                             |
  | Consumes: [holdings_snapshot]                                                     |
  | Produces: [dividend_review_findings] (Optional)                                  |
  | Screens: Dividend cut risk, payout ratio spikes, cash flow coverage               |
  +-----------------------------------------+-----------------------------------------+
                                            |
                                            v
  +-----------------------------------------------------------------------------------+
  | Step 4: Decide Rebalance Actions                                                  |
  | Skill: portfolio-manager                                                          |
  | Consumes: [allocation_report], [dividend_review_findings]                         |
  | Produces: [rebalance_actions] (Required)                                          |
  |                                                                                   |
  | [DECISION GATE 2]:                                                                |
  | Confirm explicit action list for upcoming week:                                   |
  | - BUY / SELL / HOLD with exact sizing, ticker, rationale, and price targets       |
  | - If T1-T5 anomaly detected in Step 3, defer incremental buys                     |
  +-----------------------------------------+-----------------------------------------+
                                            |
                                            v
  +-----------------------------------------------------------------------------------+
  | Step 5: Journal the Weekly Review                                                 |
  | Skill: trader-memory-core                                                         |
  | Consumes: [rebalance_actions]                                                     |
  | Produces: [weekly_journal_entry] (Required)                                       |
  | Stores review notes, decisions, and market context in trader-memory-core          |
  +-----------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog

| Artifact ID | Produced By | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `holdings_snapshot` | Step 1 | **Yes** | Steps 2, 3, `monthly-performance-review` | Complete point-in-time broker holdings, quantities, cost basis, and current valuations |
| `allocation_report` | Step 2 | **Yes** | Step 4 | Asset class, sector breakdown, single-stock weights, and drift vs target policy |
| `dividend_review_findings` | Step 3 | No (Optional) | Step 4 | T1–T5 anomaly check flags, payout ratio health, and dividend sustainability ratings |
| `rebalance_actions` | Step 4 | **Yes** | Step 5 | Explicit trade tickets (Buy, Sell, Hold, Trim, Add) with specific share amounts |
| `weekly_journal_entry` | Step 5 | **Yes** | `trader-memory-core` | Structured weekly markdown log with rationale, sentiment, and audit checkpoints |

---

## 6. Manual Review Gates & Governance

1. **Mandatory Position Reconciliation Gate**:
   - A verified `reconciliation_report` must be produced before reviewing allocation or deciding rebalances.
   - If discrepancies exist between broker balances and recorded memory (`can_continue == false`), the review **must halt** until resolved manually.
2. **Manual Trade Execution Guard**:
   - Rebalance actions are recommendations to be reviewed and executed **manually** by the trader at the brokerage. Automated execution is strictly prohibited.
3. **Dividend Anomaly Circuit Breaker**:
   - If `dividend_review_findings` flags T1–T5 anomalies (e.g. dividend reduction, suspended payout, unsustainable FCF), incremental buy orders are placed on hold.
