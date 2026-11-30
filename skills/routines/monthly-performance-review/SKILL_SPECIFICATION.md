# Skill Specification: Monthly Performance Review (`monthly-performance-review`)
## 月次パフォーマンスレビュー

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `monthly-performance-review` | Canonical identifier |
| **Display Name** | Monthly Performance Review | Japanese: 月次パフォーマンスレビュー |
| **Cadence** | Monthly | Executed on the first weekend of each month |
| **Estimated Duration** | 90 minutes | Comprehensive retrospective, pattern analysis, rule review |
| **Target Audience** | Part-Time Swing Traders, Long-Term Investors, Growth Investors | Focused on systematic feedback loops and continuous improvement |
| **Difficulty Level** | Intermediate | Multi-dimensional postmortem and rule governance |
| **API Profile** | `no-api-basic` | Operates on local trading memory, journals, and local analytics |
| **Journal Destination** | `trader-memory-core` | Permanent decision logs, rule evolutions, and monthly aggregates |

---

## 2. Core Purpose & Operational Boundaries

### When to Run
- **Timing:** First weekend of each calendar month.
- **Purpose:** Closes the foundational loop: **Plan $\rightarrow$ Trade $\rightarrow$ Record $\rightarrow$ Review $\rightarrow$ Improve**.
- **Scope:** Analyzes prior month's closed positions, open thesis health, rule adherence stats, behavioral pitfalls, and quantitative performance.

### When NOT to Run
- **NEVER SKIP ON LOSSES:** **Do not skip this review even in losing months — that is when it matters most.** Skipping painful months blinds the trader to systematic flaws.
- **Cadence Discipline:** **Do not run weekly.** Weekly reviews suffer from small-sample noise and over-reaction. Monthly cadence is strictly calibrated to observe statistical signal.

---

## 3. Skill Dependency Architecture

```
                       [monthly-performance-review]
                                    │
       ┌────────────────────────────┴────────────────────────────┐
       ▼                                                         ▼
 [Required Skills]                                       [Optional Skills]
  ├── trader-memory-core                                  ├── trade-performance-coach
  └── signal-postmortem                                   ├── backtest-expert
                                                          └── dual-axis-skill-reviewer
```

---

## 4. 6-Step Execution Pipeline & Decision Gates

```
  +-----------------------------------------------------------------------------------------+
  | Step 1: Aggregate the Month's Trades and Theses                                         |
  | Skill: trader-memory-core                                                               |
  | Produces: [monthly_aggregate] (Required)                                                |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 2: Pattern-Level Postmortem Across the Month                                       |
  | Skill: signal-postmortem                                                                |
  | Consumes: [monthly_aggregate]                                                           |
  | Produces: [aggregate_postmortem] (Required)                                             |
  |                                                                                         |
  | [DECISION GATE 1 — Pattern Classification]:                                             |
  | Categorize recurring patterns across 4 orthogonal dimensions:                           |
  | 1. Thesis Quality (Edge / Valuation / Catalyst accuracy)                                 |
  | 2. Execution Discipline (Slippage / Chasing / Premature stops)                           |
  | 3. Market Environment (Regime fit / Volatility shifts / Macro tailwinds)                 |
  | 4. Randomness (Uncorrelated bad luck vs systematic flaw)                                 |
  +-------------------------------------------+---------------------------------------------+
                                              |
                 +----------------------------+----------------------------+
                 |                                                         |
                 v                                                         v
  +-----------------------------------------+               +-------------------------------+
  | Step 3: Coach Monthly Process, Risk,    |               | Step 4: Re-Validate           |
  | and Behavior Patterns [OPTIONAL]        |               | Hypotheses via Backtest       |
  | Skill: trade-performance-coach          |               | [OPTIONAL]                    |
  | Produces:                               |               | Skill: backtest-expert        |
  | • [monthly_performance_coach_report]    |               | Produces:                     |
  | • [monthly_behavior_patterns]           |               | • [hypothesis_revalidation]   |
  | • [next_month_operating_rules]          |               +-------------------------------+
  |                                         |                              |
  | [DECISION GATE 2 — Rule Selection]:     |                              v
  | Decide disposition for proposed rules:  |               +-------------------------------+
  | ACCEPT / MODIFY / DEFER / JOURNAL-ONLY  |               | Step 5: Review Which Skills   |
  +-----------------------------------------+               | Helped or Hurt [OPTIONAL]     |
                 |                                          | Skill: dual-axis-skill-       |
                 |                                          | reviewer                      |
                 |                                          | Produces:                     |
                 |                                          | • [skill_review_findings]     |
                 |                                          +-------------------------------+
                 |                                                         |
                 +----------------------------+----------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 6: Produce Decision Log and Rule Changes                                           |
  | Skill: trader-memory-core                                                               |
  | Consumes: [aggregate_postmortem], and optional Step 3-5 artifacts                        |
  | Produces:                                                                               |
  | • [monthly_decision_log] (Required)                                                     |
  | • [rule_changes_for_next_month] (Required)                                              |
  | • [skill_improvement_backlog] (Optional)                                                |
  |                                                                                         |
  | [DECISION GATE 3 — Final Policy & Rule Modification]:                                   |
  | • Review prior_rule_adherence report from review_rule_adherence.py.                     |
  | • For each candidate rule: KEEP / EXTEND / RETIRE / SUPERSEDE.                          |
  | • SEPARATION OF CONCERNS:                                                               |
  |   - Trade-side rules: Applied to human trader behavior next month.                      |
  |   - Repo-side improvements: Backlog for code/skill enhancement.                         |
  | • ACTIVATION RULE: This artifact DOES NOT activate rules. Activation is explicitly      |
  |   performed via manage_approved_rules.py activate in pre-trade-discipline-gate.         |
  +-----------------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog & Deliverables Structure

### Required & Optional Artifacts
| Artifact ID | Step | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `monthly_aggregate` | Step 1 | **Yes** | Steps 2, 3 | All trades, closed PnL, win/loss stats, hold times, open theses |
| `aggregate_postmortem` | Step 2 | **Yes** | Steps 3, 4, 5, 6 | Root-cause analysis classified into Thesis, Execution, Regime, Luck |
| `monthly_performance_coach_report` | Step 3 | No | Step 6 | Psychological & risk performance feedback from coach |
| `monthly_behavior_patterns` | Step 3 | No | Step 6 | Identified behavioral tendencies (FOMO, overtrading, revenge) |
| `next_month_operating_rules` | Step 3 | No | Step 6 | Coach-proposed operating rules |
| `hypothesis_revalidation` | Step 4 | No | Step 6 | Backtest verification of recurring trade setups under recent regime |
| `skill_review_findings` | Step 5 | No | Step 6 | Retrospective evaluation of which platform skills provided edge |
| `monthly_decision_log` | Step 6 | **Yes** | Permanent Log | Categorized summary of what worked vs what failed |
| `rule_changes_for_next_month` | Step 6 | **Yes** | `pre-trade-discipline-gate` | Position sizing, entry criteria, stop policies, regime filters |
| `skill_improvement_backlog` | Step 6 | No | Repo Dev | Identified gaps in automated scripts, screeners, or workflows |

### Separation in Final Outputs
1. **Trade-Side Output (`rule_changes_for_next_month`)**: Directly constrains and guides human execution and position sizing in the upcoming month.
2. **Repo-Side Output (`skill_improvement_backlog`)**: Feedback into system development (e.g. improving C++ screeners, tightening data ingestion, or refining risk models).

---

## 6. Critical Review Principles & Anti-Footguns

1. **Process vs Outcome Decoupling**:
   - A good decision that lost money due to unpredictable random shock is **not** a reason to abandon a sound rule.
   - A bad decision (breaking sizing limits) that made money is an **accident**, not a success.
2. **Pruning Bias (Subtraction over Addition)**:
   - Do not just pile on more rules each month.
   - Actively **retire or downgrade** rules that add friction without demonstrable edge.
3. **No Automatic Rule Activation**:
   - Compiling the decision log records trader intent.
   - Rules are strictly activated in code/gates through the separate explicit command:
     ```bash
     python scripts/manage_approved_rules.py activate --rule <rule_id>
     ```
4. **Adherence Report Context**:
   - Review rule adherence counts from `review_rule_adherence.py --month <month>` before finalizing Step 6.
   - Self-reported gate acknowledgements must be interpreted with context; low adherence prompts inquiry into why the rule was resisted, not automatic abolition.
