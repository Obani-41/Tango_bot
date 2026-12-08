# Skill Specification: Stockbee 20% Study Daily (`stockbee-20pct-study-daily`)
## Stockbee 20%値動き日次研究

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `stockbee-20pct-study-daily` | Canonical identifier |
| **Display Name** | Stockbee 20% Study Daily | Japanese: Stockbee 20%値動き日次研究 |
| **Cadence** | Daily | Executed post-market close (or historical backfill mode) (~30 min) |
| **Target Audience** | Part-Time Swing Traders, Growth Investors, Strategy Researchers | Systematic study of explosive momentum movers (+20% / -20%) |
| **Difficulty Level** | Advanced | Quantitative cohort tracking, catalyst taxonomy, survivorship checks |
| **API Profile** | `mixed` | Market price data, fundamental filings, news archives |
| **Journal Destination** | `trader-memory-core` | Structured repository of accepted lessons and model book examples |

---

## 2. Objective, Research Boundaries & Negative Constraints

### When to Run
- **Timing:** Daily after US equity market close, or during historical deep-dive research sessions.
- **Core Methodology:** Based on the Stockbee momentum framework:
  1. Identify all US equities making extreme single-day moves ($\ge +20\%$ or $\le -20\%$).
  2. Classify the underlying catalyst (earnings, guidance, biotech FDA approval, buyout, macro shock, short squeeze).
  3. Evaluate chart context (breakout from multi-month consolidation, gap-and-go, parabolic exhaustion, breakdown).
  4. Track forward returns across forward observation windows (Day +3, Day +5, Day +10, Day +20) once outcomes mature.
  5. Build a permanent "Model Book" of market leaders and catastrophic failures to identify repeatable trading edges.

### Hard Operational Boundaries (`when_not_to_run`)
1. **NOT a Buy/Sell Signal Workflow**: This is an observational and statistical research framework. Extreme movers are **never** to be bought automatically without structured trade plans and risk gates.
2. **No Premature Rule Promotion**: Never promote a trading rule from small sample sizes ($N < 30$), anecdotal cherry-picking, or unverified outliers.
3. **Survivorship Bias Guard**: Historical backfills performed on current-only universes (excluding delisted or bankrupt companies) must be explicitly flagged with survivorship-bias disclaimers.
4. **No Ad-Hoc Rule Ingestion**: Lessons learned do **not** immediately mutate active trading rules; they feed into `monthly-performance-review` for structured governance.

---

## 3. Skill Dependency Architecture

```
                       [stockbee-20pct-study-daily]
                                     │
      ┌──────────────────────────────┴──────────────────────────────┐
      ▼                                                             ▼
[Required Skills]                                           [Optional Skills]
 └── stockbee-20pct-study                                    ├── trader-memory-core
                                                             ├── edge-candidate-agent
                                                             ├── edge-hint-extractor
                                                             ├── stockbee-episodic-pivot-analyzer
                                                             ├── theme-detector
                                                             └── backtest-expert
```

---

## 4. 5-Step Execution Pipeline & Decision Gates

```
  +-----------------------------------------------------------------------------------------+
  | Step 1: Scan Daily +20% and -20% Movers                                                 |
  | Skill: stockbee-20pct-study                                                             |
  | Produces: [twenty_pct_mover_events]                                                     |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 2: Classify Catalyst, Chart Context, Theme Cluster, and Risk Flags                 |
  | Skill: stockbee-20pct-study                                                             |
  | Consumes: [twenty_pct_mover_events]                                                     |
  | Produces: [classified_event_study]                                                      |
  | (Catalyst taxonomy: EP, FDA, buyout, dilution, fraud, short squeeze, cluster theme)      |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 3: Update Matured Forward Outcomes for Prior 20% Study Records                     |
  | Skill: stockbee-20pct-study                                                             |
  | Consumes: [classified_event_study]                                                      |
  | Produces: [matured_event_outcomes]                                                      |
  | (Evaluates real T+3, T+5, T+10, T+20 maximum favorable excursion & drawdown)            |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 4: Summarize Cohorts and Export Edge Hints                                         |
  | Skill: stockbee-20pct-study                                                             |
  | Consumes: [matured_event_outcomes]                                                      |
  | Produces: [twenty_pct_cohort_summary], [edge_hints_yaml] (Optional)                     |
  | Downstream Hints: monthly-performance-review                                            |
  |                                                                                         |
  | [DECISION GATE 1 — Sample Size & Execution Realism Gate]:                               |
  | • Does the cohort pattern have sufficient sample size (N >= 30)?                        |
  | • Is the outcome distribution stable across different market regimes?                  |
  | • Is execution realistic (adequate float, liquidity, no unfillable pre-market gaps)?     |
  | • PROMOTE to edge research if criteria met; otherwise keep as journal observation only. |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 5: Log Accepted Lessons [OPTIONAL]                                                 |
  | Skill: trader-memory-core                                                               |
  | Consumes: [twenty_pct_cohort_summary], [edge_hints_yaml]                                |
  | Produces: [accepted_lessons_log]                                                        |
  | Downstream Hints: monthly-performance-review                                            |
  |                                                                                         |
  | [DECISION GATE 2 — Rule Candidate Disposition]:                                         |
  | • ACCEPTED: Documented and queued for evaluation in monthly-performance-review.         |
  | • PENDING: Promising setup requiring further statistical accumulation.                 |
  | • REJECTED: Low statistical edge, excessive gap risk, or non-repeatable phenomenon.     |
  +-----------------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog

| Artifact ID | Step | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `twenty_pct_mover_events` | Step 1 | **Yes** | Step 2 | Raw tabular list of all equities printing $\ge 20\%$ or $\le -20\%$ on the session. |
| `classified_event_study` | Step 2 | **Yes** | Step 3 | Detailed event breakdown: catalyst type, consolidation duration, float, volume multiple. |
| `matured_event_outcomes` | Step 3 | **Yes** | Step 4 | Historical cohort entries that have completed their forward tracking window. |
| `twenty_pct_cohort_summary` | Step 4 | **Yes** | `monthly-performance-review` | Aggregate win rate, median gain, max drawdown, and continuation probability by cohort. |
| `edge_hints_yaml` | Step 4 | No | `monthly-performance-review` | Formal machine-readable hypothesis specifications for backtesting. |
| `accepted_lessons_log` | Step 5 | No | `monthly-performance-review` | Curated insights, structural observations, and model book screenshots/notes. |

---

## 6. Critical Review Principles & Anti-Footguns

1. **Chart Inspection Mandatory**: Always inspect representative winner charts and representative failure charts visually. Pure tabular statistics hide un-tradable gap dynamics.
2. **Clear Separation of 3 States**:
   - **Observation**: "Stock XYZ gapped +35% on earnings and ran another 15%."
   - **Research Hypothesis**: "Consolidation breakouts on >300% volume with EPS growth >50% have positive expectancy over 5 days."
   - **Executable Trade Plan**: Defined entry trigger, stop-loss price, position size, and exit rules.
3. **Survivorship Bias Disclaimer**: Any retrospective study run without point-in-time delisted stock data must state: `SURVIVORSHIP_BIAS_PRESENT: TRUE`.
4. **Cadence Feeder**: Daily study findings flow into `monthly-performance-review`. Do not modify live trading parameters on the fly based on a single day's 20% mover list.
