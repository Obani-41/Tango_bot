# Skill Specification: Shapiro COT Contrarian (`shapiro-contrarian`)
## Shapiro式COT逆張り

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `shapiro-contrarian` | Canonical identifier |
| **Display Name** | Shapiro COT Contrarian | Japanese: Shapiro式COT逆張り |
| **Cadence** | Weekly | Executed weekly after CFTC COT publication (Friday ~3:30pm ET) |
| **Estimated Duration** | 60 minutes | Cross-market COT scan, news-reaction verification, and futures sizing |
| **Target Audience** | Futures Contrarian Traders | Structural positioning fades, extreme sentiment reversals |
| **Difficulty Level** | Advanced | Requires multi-source synthesis (CFTC COT, wire news, technical reversals) |
| **API Profile** | `fmp-required` | Financial Modeling Prep / CFTC COT data feed |
| **Journal Destination** | `trader-memory-core` | `IDEA` / `ENTRY_READY` with attached futures contract specification |

---

## 2. Objective, Data Lag & Negative Operational Boundaries

### When to Run
- **Timing:** Weekly on Friday afternoons (~3:30pm ET) or over the weekend following the official CFTC Commitment of Traders (COT) report release.
- **Coverage:** Approximately 65 CFTC-regulated futures markets across index, currency, energy, metals, and agricultural complexes.
- **Core Strategy:** Exploit speculative crowding extremes. A contrarian fade is constructed **only** when speculative positioning hits a 3-year extreme AND is confirmed by both:
  1. A news-reaction failure (price fails to advance on bullish news or fails to drop on bearish news), and
  2. A weekly price-action reversal (key reversal, failed breakout, or failed extreme) with a clear swing stop.

### Data Lag Awareness & Negative Boundaries (`when_not_to_run`)
1. **3-Day COT Latency**: The Friday COT report reflects open interest as of Tuesday close. Treat the positioning data as an end-of-Tuesday snapshot, **never as live intraday data**.
2. **Never Run Intraday**: The edge is structural and positioning-driven over multi-week horizons. Do not run as an intraday scalping tool.
3. **Crowding Alone is NOT a Signal**: Extreme positioning can remain extreme during powerful trends. Sizing and execution require the full 3-way confirmation (`READY_FOR_PLAN`).
4. **Futures Markets Only**: Covers CFTC futures contracts only; **do not use for equities**.
5. **Manual Broker Execution**: All trades must be entered manually at the futures broker. No automated order placement.

---

## 3. Skill Dependency Matrix

```
                          [shapiro-contrarian]
                                    │
    ┌───────────────────────────────┼───────────────────────────────┐
    ▼                               ▼                               ▼
[cot-contrarian-detector]   [news-reaction-failure]        [technical-analyst]
    │                               │                               │
    └───────────────────────┬───────┴───────────────────────────────┘
                            ▼
                [contrarian-setup-gate]
                            │
                            ▼
                [futures-position-sizer]
                            │
                            ▼
                  [trader-memory-core]
```

---

## 4. 6-Step Execution Pipeline & Decision Gates

```
  +-----------------------------------------------------------------------------------------+
  | Step 1: Screen COT Crowding                                                             |
  | Skill: cot-contrarian-detector                                                          |
  | Produces: [cot_crowding_report]                                                         |
  |                                                                                         |
  | [DECISION GATE 1 — 3-Year COT Index Extreme]:                                           |
  | • Is the market at a 3-year COT index extreme (CROWDED_LONG or CROWDED_SHORT)?          |
  | • Crowding alone is NOT a signal. Only genuine extremes carry forward.                  |
  +-------------------------------------------+---------------------------------------------+
                                              │
                       +----------------------+----------------------+
                       │                                             │
                       ▼                                             ▼
  +-----------------------------------------+   +-------------------------------------------+
  | Step 2: Check News-Reaction Failure     |   | Step 3: Confirm Weekly Price-Action       |
  | Skill: news-reaction-failure-analyzer   |   | Skill: technical-analyst                  |
  | Consumes: [cot_crowding_report]         |   | Consumes: [cot_crowding_report]           |
  | Produces: [news_failure_verdict]        |   | Produces:                                 |
  |                                         |   | [price_action_confirmation_report]        |
  | [DECISION GATE 2 — News Failure]:       |   |                                           |
  | • Did price fail to react to crowd-     |   | [DECISION GATE 3 — Technical Reversal]:   |
  |   favorable news?                       |   | • Weekly chart reversal confirmed?        |
  | • Must be backed by curated primary/    |   |   (Key reversal, failed breakout, or      |
  |   wire news URLs.                       |   |   failed extreme).                        |
  | • Drop NOT_CONFIRMED / INSUFFICIENT.    |   | • Swing stop clearly defined?             |
  +-----------------------------------------+   +-------------------------------------------+
                       │                                             │
                       └──────────────────────┬──────────────────────┘
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 4: Synthesize the Contrarian Setup Gate                                            |
  | Skill: contrarian-setup-gate                                                            |
  | Consumes: [cot_crowding_report], [news_failure_verdict],                                 |
  |           [price_action_confirmation_report]                                            |
  | Produces: [contrarian_setup_gate_report]                                                 |
  |                                                                                         |
  | [DECISION GATE 4 — Triple-Confirmation Fail-Closed Gate]:                              |
  | • ALL THREE must be CONFIRMED -> setup_status == READY_FOR_PLAN                         |
  | • FAIL-CLOSED: CROWDED, WATCHING_PRICE, REJECTED, or INSUFFICIENT_EVIDENCE halt here!  |
  |   (Only READY_FOR_PLAN markets proceed to sizing).                                      |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 5: Size the Futures Position                                                       |
  | Skill: futures-position-sizer                                                           |
  | Consumes: [contrarian_setup_gate_report] + Operator Inputs (--entry, --account, --risk)  |
  | Produces: [futures_position_size]                                                       |
  | Enforces contract multipliers, point values, dollar risk budget, and margin limits.     |
  +-------------------------------------------+---------------------------------------------+
                                              │
                                              ▼
  +-----------------------------------------------------------------------------------------+
  | Step 6: Register the Contrarian Thesis                                                  |
  | Skill: trader-memory-core                                                               |
  | Consumes: [futures_position_size], [contrarian_setup_gate_report]                       |
  | Produces: [contrarian_thesis_entry]                                                     |
  |                                                                                         |
  | [DECISION GATE 5 — 4-Step Registration Sequence]:                                       |
  | 1. Create the IDEA thesis first (register()).                                           |
  | 2. Attach SIZED report with attach-futures-position (persists contracts, direction,    |
  |    multiplier, USD currency, and risk onto position).                                   |
  | 3. Link upstream reports (COT, News Failure, Technical, Gate) via                      |
  |    thesis_store.link_report() to create a complete auditable evidence chain.            |
  | 4. LIFECYCLE RULE: Never transition to ACTIVE until an actual fill occurs at the broker.|
  |    Verify per-trade risk and total portfolio heat before order entry.                   |
  +-----------------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog

| Artifact ID | Produced By | Consumed By | Required | Description |
| :--- | :---: | :---: | :---: | :--- |
| `cot_crowding_report` | Step 1 | Steps 2, 3, 4, 6 | **Yes** | 3-year COT index percentile analysis across ~65 futures markets. |
| `news_failure_verdict` | Step 2 | Steps 4, 6 | **Yes** | Verification of price non-responsiveness to consensus wire news. |
| `price_action_confirmation_report` | Step 3 | Steps 4, 6 | **Yes** | Weekly reversal pattern confirmation and swing stop placement. |
| `contrarian_setup_gate_report` | Step 4 | Steps 5, 6 | **Yes** | Fail-closed gate outcome (`READY_FOR_PLAN` vs others). |
| `futures_position_size` | Step 5 | Step 6 | **Yes** | Contract count, tick value, dollar risk, and sizing status. |
| `contrarian_thesis_entry` | Step 6 | Permanent Memory | **Yes** | Auditable thesis record in `trader-memory-core` with attached futures spec. |

---

## 6. Critical Operational Protocols & Anti-Footguns

1. **Triple-Confirmation Requirement**: Sizing and entry require all 3 legs confirmed:
   $$\text{Contrarian Edge} = \text{Crowding Extreme} \land \text{News Reaction Failure} \land \text{Weekly Price Reversal}$$
2. **Mandatory Sizer Parameters**: Step 5 requires operator-supplied arguments (`--entry`, `--account-size`, `--risk-pct`); the gate does not fabricate account capital or custom entry levels.
3. **Margin Reality Check**: Futures initial and maintenance margin requirements are broker- and exchange-dependent and vary during market stress. Margin must be verified directly with the broker.
4. **Registration Order**:
   - `register()` creates the `IDEA` thesis.
   - `attach-futures-position` attaches contracts and risk metrics to the existing thesis.
   - `thesis_store.link_report()` links the upstream evidence artifacts.
   - `open-position` is called **only** after a real fill happens at the broker.
5. **No Automatic Order Submission**: Step 6 concludes at `IDEA` / `ENTRY_READY`.
