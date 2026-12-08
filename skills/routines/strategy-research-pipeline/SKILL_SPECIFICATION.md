# Skill Specification: Strategy Research Pipeline (`strategy-research-pipeline`)
## 戦略リサーチパイプライン

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `strategy-research-pipeline` | Canonical identifier |
| **Display Name** | Strategy Research Pipeline | Japanese: 戦略リサーチパイプライン |
| **Cadence** | Ad-hoc | Triggered during systematic offline research (~60 min) |
| **Target Audience** | Strategy Researchers, Quantitative Analysts | Offline edge discovery, hint extraction, and backtest evaluation |
| **Difficulty Level** | Advanced | Parquet data audits, dated deterministic hint loops, multi-metric scoring |
| **API Profile** | `no-api-basic` | Strictly offline; uses local dated OHLCV parquet files with zero API calls |
| **Required Skills** | `edge-candidate-agent`, `edge-hint-extractor`, `backtest-expert` | Complete 3-skill research and assessment chain |
| **Optional Skills** | `[]` | None |

---

## 2. Objective, Research Boundaries & Negative Constraints

### Objective & Philosophy
The **Strategy Research Pipeline** establishes a rigorous, scientifically reproducible protocol for offline trading strategy discovery and evaluation. Rather than relying on curve-fitted ad-hoc observations or subjective hunches, this pipeline enforces:
1. **Deterministic Candidate Detection**: Initial market anomalies and candidate strategies are detected directly from a local, dated EOD OHLCV parquet file.
2. **Dated Edge Hint Extraction**: Extracted market characteristics and anomaly patterns are formalized into a dated `hints.yaml` file.
3. **Reproducible Redetection**: Candidate strategies are redetected against the exact same data source and as-of date using the extracted hints, writing into an isolated output directory.
4. **Independent Backtest Quality Assessment**: Once a research ticket is produced and evaluated by an external backtesting engine, standardized statistical metrics are scrutinized by `backtest-expert` to issue a definitive disposition (`Deploy`, `Refine`, `Abandon`, or `HOLD`).

### When to Run
- Run during offline quantitative research cycles using a validated, point-in-time local EOD OHLCV parquet file.
- Run when a research ticket requires rigorous qualification before code commit, or when backtest results need independent audit against over-fitting and transaction friction assumptions.

### Hard Negative Boundaries (`when_not_to_run`)
1. **No Undated or Unverified Data:** Never execute against unversioned, undated, or unverified price datasets. Data must have verifiable provenance and a fixed `--as-of` date.
2. **In-Band Backtest Execution Forbidden:** This routine **does not execute backtests**. Backtesting must be run separately with dedicated simulation engines. This pipeline only ingests and audits traceable, independently generated metrics.
3. **No Metric Mixing:** Never evaluate metrics from another ticket, another universe, or a different backtest date range. Provenance must match the exact strategy ticket.
4. **No External Pipeline Bleed:** Do not export strategies to external production pipelines (`--export-strategies-dir` and `--pipeline-root` are explicitly prohibited).
5. **No Trading Authorization:** A `Deploy` quality score is **never an authorization to trade real funds** or submit live broker orders. It is strictly an offline research grading.

---

## 3. Skill Dependency Architecture & Data Flow

```
                     [strategy-research-pipeline]
                                  │
      ┌───────────────────────────┼───────────────────────────┐
      ▼                           ▼                           ▼
[edge-candidate-agent]  [edge-hint-extractor]         [backtest-expert]
 (Step 1 & Step 3)           (Step 2)                     (Step 4)
```

### Artifact Lineage Diagram

```
  Local EOD OHLCV Parquet
  + Fixed --as-of Date
           │
           ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ Step 1: Detect Initial Candidates                           │
  │ Skill: edge-candidate-agent                                 │
  └──────────────────────────────┬──────────────────────────────┘
                                 │ produces: initial_market_summary,
                                 │           initial_anomalies,
                                 │           initial_tickets (optional)
                                 ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ Step 2: Extract Dated Deterministic Edge Hints              │
  │ Skill: edge-hint-extractor                                  │
  │ (Consumes initial_market_summary & initial_anomalies)       │
  └──────────────────────────────┬──────────────────────────────┘
                                 │ produces: edge_hints (hints.yaml)
                                 ▼
  ┌─────────────────────────────────────────────────────────────┐
  │ Step 3: Redetect Final Tickets (Same OHLCV & As-Of Date)    │
  │ Skill: edge-candidate-agent                                 │
  │ (Consumes edge_hints; writes to separate output directory)   │
  │                                                             │
  │ [DECISION GATE 1 — Input Alignment & Candidate Worthiness]  │
  │ • Same OHLCV file and --as-of date used?                    │
  │ • --hints points to Step 2 hints.yaml?                      │
  │ • Is there a final ticket worth testing? If no -> STOP.     │
  └──────────────────────────────┬──────────────────────────────┘
                                 │ produces: final_research_tickets
                                 ▼
                    [External Offline Backtest Run]
                    (Outside routine execution)
                                 │
                                 ▼ Backtest metrics + friction logs
  ┌─────────────────────────────────────────────────────────────┐
  │ Step 4: Evaluate Separately Measured Backtest Results       │
  │ Skill: backtest-expert                                      │
  │ (Consumes final_research_tickets + backtest metrics)        │
  │                                                             │
  │ [DECISION GATE 2 — Metric Provenance & Verification Gate]   │
  │ • All supplied metrics match ticket strategy & universe?    │
  │ • Total trades, win rate, avg win/loss, DD, years present?  │
  │ • Was slippage actually modeled and tested?                 │
  │ • Any unknown or mismatch? -> Mandatory HOLD status.        │
  └──────────────────────────────┬──────────────────────────────┘
                                 │ produces: backtest_quality_assessment
                                 ▼
                   [Research Ticket Disposition]
                   (Deploy / Refine / Abandon / HOLD)
```

---

## 4. 4-Step Execution Pipeline & Decision Gates

### Step-by-Step Specification

#### Step 1: Detect Initial Candidates from Local OHLCV
- **Skill:** `edge-candidate-agent`
- **Inputs:** Local dated OHLCV parquet path, explicit `--as-of` timestamp.
- **Outputs:** `initial_market_summary`, `initial_anomalies`, `initial_tickets` (optional).
- **Gate:** None (Exploratory candidate scan).

#### Step 2: Extract Dated Deterministic Edge Hints
- **Skill:** `edge-hint-extractor`
- **Dependencies:** Step 1
- **Inputs:** Consumes `initial_market_summary` and `initial_anomalies` from Step 1.
- **Outputs:** `edge_hints` (`hints.yaml`).
- **Audit Requirement:** The extractor must be invoked with the exact same `--as-of` date, and the generated `hints.yaml` must record this timestamp explicitly in its header.

#### Step 3: Redetect Final Tickets with the Same OHLCV and As-Of Date
- **Skill:** `edge-candidate-agent`
- **Dependencies:** Step 1, Step 2
- **Inputs:** Consumes `edge_hints`.
- **Execution Rules:** 
  - Must use the identical local `--ohlcv` parquet file.
  - Must use the identical `--as-of` date.
  - Must pass `--hints path/to/step2/hints.yaml`.
  - Must output into a fresh, distinct directory (e.g., `output/final_tickets/`) to avoid clobbering Step 1 files.
  - Must NOT pass `--export-strategies-dir` or `--pipeline-root`.
- **Decision Gate 1 (Input Alignment & Ticket Worthiness):**
  - *Question:* Was the same local OHLCV file and `--as-of` date used as in Step 1, with `--hints` pointing to Step 2's `hints.yaml` and a separate output directory? Is there a final ticket worth testing?
  - *Action:* If alignment fails or no viable ticket emerges, **STOP HERE**. Do not proceed to backtesting or evaluation.

#### Step 4: Evaluate Separately Measured Backtest Results
- **Skill:** `backtest-expert`
- **Dependencies:** Step 3
- **Inputs:** Consumes `final_research_tickets` alongside independently executed backtest metrics.
- **Required Metrics:**
  - `total-trades` (integer)
  - `win-rate` (percentage / float)
  - `avg-win-pct` (percentage / float)
  - `avg-loss-pct` (percentage / float)
  - `max-drawdown-pct` (percentage / float)
  - `years-tested` (float)
  - `num-parameters` (integer degree of freedom)
  - `--slippage-tested` flag (passed **only** if execution friction and commission were realistically modeled).
- **Decision Gate 2 (Metric Provenance & Verification Gate):**
  - *Question:* Before invoking the evaluator, can the operator match all supplied metrics to this final ticket's strategy, universe, time period, and cost assumptions? Are all required metrics present, with slippage actually tested?
  - *Action:* If any answer is **no** or **unknown**, immediately issue a **`HOLD`** verdict without scoring. A `Deploy`/`Refine`/`Abandon` score is strictly an offline assessment and never approval to trade real capital.

---

## 5. Artifacts Catalog & Data Contracts

| Artifact ID | Produced By | Required | Downstream Consumers | Description |
| :--- | :---: | :---: | :--- | :--- |
| `initial_market_summary` | Step 1 | **Yes** | Step 2 | Market regime, volatility distribution, and breadth metrics from initial OHLCV scan. |
| `initial_anomalies` | Step 1 | **Yes** | Step 2 | Statistical outliers, volume shocks, momentum anomalies identified in the dataset. |
| `initial_tickets` | Step 1 | No | Step 2 / Reference | Raw preliminary candidate strategy hypotheses. |
| `edge_hints` | Step 2 | **Yes** | Step 3 | Structured, deterministic hint definitions (`hints.yaml`) with verified `--as-of` date. |
| `final_research_tickets` | Step 3 | **Yes** | Step 4 | Finalized, candidate strategy tickets ready for independent backtesting. |
| `backtest_quality_assessment` | Step 4 | **Yes** | Strategy Archive | Comprehensive score, statistical robustness report, and disposition verdict. |

### Sample Data Contracts

#### 1. `edge_hints` (`hints.yaml`) Contract
```yaml
schema_version: 1
as_of_date: "2026-10-20"
source_ohlcv: "data/eod_us_equities_20261020.parquet"
extracted_hints:
  - hint_id: "HINT-VOL-EXPANSION-01"
    anomaly_type: "VOLUME_SURGE_BREAKOUT"
    universe_filter: "ADV20_GT_2M_PRICE_GT_10"
    trigger_rule: "volume > 2.5 * sma(volume, 50) and close > highest(close, 20)[1]"
    holding_window_days: 5
    historical_support_n: 142
```

#### 2. `final_research_tickets` Contract
```yaml
ticket_id: "TICK-20261020-MOMBURST-03"
as_of_date: "2026-10-20"
strategy_name: "PostConsolidationMomentumBurst"
universe: "Russell 2000 Liquid"
parameters:
  consolidation_bars: 15
  breakout_threshold_pct: 4.5
  volume_multiple: 2.0
  profit_target_r: 2.5
  stop_loss_r: 1.0
backtest_requirements:
  benchmark: "IWM"
  slippage_model: "5bps_fixed_plus_half_spread"
  min_years: 5.0
```

#### 3. `backtest_quality_assessment` Contract
```yaml
assessment_id: "EVAL-20261020-TICK-03"
ticket_id: "TICK-20261020-MOMBURST-03"
timestamp: "2026-10-20T17:45:00Z"
inputs_verified:
  total_trades: 418
  win_rate_pct: 54.3
  avg_win_pct: 6.8
  avg_loss_pct: -3.1
  max_drawdown_pct: 14.2
  years_tested: 7.5
  num_parameters: 5
  slippage_modeled: true
verdict: "REFINE"
confidence_score: 72.4
findings:
  - "Robust trade count (N=418) and favorable win/loss ratio (2.19)."
  - "Drawdown acceptable at 14.2% over 7.5 years."
  - "Warning: Return distribution shows mild skewness concentrated in 2024 tech regime."
action_plan: "Run regime-sliced sub-period stress tests before reconsidering Deploy."
```

---

## 6. Critical Manual Review Principles & Anti-Footguns

1. **The Determinism Rule (Identical Data & Timestamp):**
   - Candidate detection in Step 1 and redetection in Step 3 must consume the exact same `--ohlcv` parquet file and the exact same `--as-of` date.
   - Any modification of the underlying parquet file between Step 1 and Step 3 invalidates the run.

2. **No External Pipeline Bleed:**
   - Strategy tickets must remain strictly local to the workspace research folder.
   - Passing `--export-strategies-dir` or `--pipeline-root` is strictly prohibited to prevent unvetted research hypotheses from contaminating production execution systems.

3. **Real Friction Audit (`--slippage-tested` Truthfulness):**
   - Frictionless backtests produce fantasy returns.
   - The `--slippage-tested` flag must **only** be passed if execution costs, bid-ask spread, and realistic slippage were explicitly simulated. If zero commissions and zero slippage were assumed, `--slippage-tested` must be omitted.

4. **Look-Ahead & Survivorship Bias Audits:**
   - The automated scoring CLI checks statistical metrics; it **cannot** detect look-ahead bias (e.g., using end-of-day close to trigger at intra-day open) or survivorship bias (e.g., filtering on current index constituents).
   - The researcher must independently verify that corporate actions, delisted tickers, and point-in-time index memberships are accounted for.

5. **The Mandatory `HOLD` Protocol:**
   - If any metric is missing, unlinked, or sourced from an unverified backtest run, the operator must mark the ticket as **`HOLD`** without scoring. Never guess or interpolate missing backtest parameters.

6. **Deploy Score Is NOT Capital Approval:**
   - A `Deploy` verdict from `backtest-expert` signifies high statistical quality and low over-fitting risk. It is **not** an order authorization or approval to allocate real capital. Live deployment requires formal risk committee approval and paper-trading incubation.
