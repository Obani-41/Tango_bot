# Skill Specification: Offline Holdings Review (`portfolio-holdings-review`)
## オフライン保有配分レビュー

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `portfolio-holdings-review` | Canonical identifier |
| **Display Name** | Offline Holdings Review | Japanese: オフライン保有配分レビュー |
| **Cadence** | Weekly | Lightweight weekly check (~15 minutes) |
| **Target Audience** | Long-Term Investors, Beginners | Simple offline portfolio sanity check |
| **Difficulty Level** | Beginner | Single-step execution with no API key dependencies |
| **API Profile** | `no-api-basic` | **Zero credentials required**; operates purely on local files |
| **Journal Destination** | N/A (Local report only) | Does not write to `trader-memory-core` |

---

## 2. Objective, Scope & Negative Boundaries

### When to Run
- **Objective:** Review a local USD-equity CSV file or a previously saved Alpaca positions JSON snapshot **without requiring live broker credentials or network access**.
- **Execution Command:**
  ```bash
  python portfolio-manager/scripts/review_csv.py \
    --input <path_to_csv_or_json> \
    --as-of <timezone_aware_timestamp> \
    --output-dir reports/<unique_run_id> \
    [--input-format alpaca-json]
  ```
- **Output:** Generates a focused, limited allocation report showing gross holdings percentages and concentration.

### When NOT to Run & Hard Boundaries
1. **No Account-Level Metrics:** This routine does **not** calculate account-level cash balances, net equity, margin leverage, overall drawdown, or dividend health.
2. **No Trade Recommendations:** Gross allocation weights are descriptive arithmetic, **not** trade recommendations or authorization to rebalance.
3. **No Reconciliation:** This tool does **not** reconcile broker state against `trader-memory-core` position memory. For full brokerage analysis and actionable rebalancing, use the reconciled `core-portfolio-weekly` workflow.
4. **No Side Effects:** Does **not** place orders, call broker APIs, modify database states, or write trader memory records.

---

## 3. Skill Dependency & Input Requirements

```
                       [portfolio-holdings-review]
                                    │
                            [Required Skills]
                             └── portfolio-manager
                            [Optional Skills]
                             └── None (Standalone)
```

### Mandatory Manual Inputs
1. **`holdings_input`** (`schema_ref: skills/portfolio-manager/references/csv-holdings-review.md`):
   - Path to local validated USD-equity CSV, or a saved Alpaca positions JSON.
2. **`source_as_of`** (`schema_ref: skills/portfolio-manager/references/csv-holdings-review.md`):
   - Timezone-aware ISO-8601 timestamp representing when the snapshot was exported.
   - Freshness and completeness are **not** inferred; the operator must explicitly declare the data timestamp.

---

## 4. Single-Step Workflow

```
  +-----------------------------------------------------------------------------------------+
  | Step 1: Validate Local Holdings and Review Gross Allocation                             |
  | Skill: portfolio-manager                                                                |
  | Input: [holdings_input] (CSV / Alpaca JSON), [source_as_of]                             |
  | Produces: [holdings_allocation_report] (JSON + Markdown)                                 |
  | Decision Gate: None (Descriptive informational output only)                             |
  +-----------------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog

| Artifact ID | Produced By | Required | Format | Description |
| :--- | :---: | :---: | :--- | :--- |
| `holdings_allocation_report` | Step 1 | **Yes** | JSON & Markdown | Gross allocation breakdown across symbols and sectors based strictly on the supplied local file. |

---

## 6. Manual Review Checklist & Security Guidelines

- [ ] **Single-Account Scope**: Confirm the input file represents a single investment account, not mixed accounts.
- [ ] **Timestamp Accuracy**: Verify the `--as-of` timestamp matches the actual file export time.
- [ ] **No Trading Authorization**: Acknowledge that gross weights are not account exposure and do not authorize trade execution.
- [ ] **Privacy & Confidentiality**: Keep real personal holdings files and generated reports on local storage. Never commit personal account data to public repositories.
- [ ] **Format Flag**: Only pass `--input-format alpaca-json` when analyzing a saved Alpaca JSON file; default is standard CSV.
