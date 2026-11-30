# Skill Specification: Multi-Asset Opportunity Daily (`multi-asset-opportunity-daily`)
## マルチアセット投資機会の日次確認

---

## 1. Metadata & Classification

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **Schema Version** | `1` | Routine / Skill Standard v1 |
| **Skill ID** | `multi-asset-opportunity-daily` | Canonical identifier |
| **Display Name** | Multi-Asset Opportunity Daily | Japanese: マルチアセット投資機会の日次確認 |
| **Cadence** | Daily | Pre-market or early trading session scan (~45 minutes) |
| **Target Audience** | Part-Time Swing Traders, Growth Investors, Macro Discretionary Traders | Multi-layer top-down macro + thematic asset allocation |
| **Difficulty Level** | Intermediate | Cross-asset synthesis (Equities, Commodities-via-proxies, Options expressions) |
| **API Profile** | `mixed` | Macro data, news feeds, market scanners, local trade memory |
| **Journal Destination** | `trader-memory-core` | Formally logs `IDEA` and `ENTRY_READY` trade candidates |

---

## 2. Prerequisites & Negative Operational Boundaries

### Prerequisite Workflow Gate
- **`market-regime-daily` (`exposure_decision`)**:
  - Multi-asset opportunity scanning requires a **non-restrictive exposure posture**.
  - **Skip entirely** on `cash-priority` days.
  - **Reduce scope** on `restrict` days.

### When NOT to Run & Hard Constraints
1. **Cash-Priority Circuit Breaker**: If `market-regime-daily` emits a `cash-priority` exposure posture, **do not run this scan**. Capital preservation overrides idea generation.
2. **Not Buy/Sell Signals**: Hypothesis cards carry `manual_review_required: true`. They are structured hypotheses for human review and sign-off, **never automated signals**.
3. **Forex Isolation Rule**: Foreign exchange (Forex) outputs are strictly `research_only: true`. **Never** feed forex trade expressions into broker order execution channels.
4. **Mandatory Exit Definition**: Every single hypothesis card **must** carry both a positive catalyst thesis AND an explicit kill/invalidation criterion before moving forward.

---

## 3. Skill Dependency Matrix

```
                       [multi-asset-opportunity-daily]
                                      │
       ┌──────────────────────────────┴──────────────────────────────┐
       ▼                                                             ▼
 [Required Skills]                                           [Optional Skills]
  ├── macro-regime-detector                                   ├── market-news-analyst
  ├── theme-detector                                          ├── market-environment-analysis
  ├── trade-hypothesis-ideator                                ├── sector-analyst
  ├── position-sizer                                          ├── scenario-analyzer
  └── trader-memory-core                                      └── stanley-druckenmiller-investment
```

---

## 4. 6-Step Execution Pipeline & Decision Gates

```
  +-----------------------------------------------------------------------------------------+
  | Step 1: Refresh Macro Regime Context                                                    |
  | Skill: macro-regime-detector                                                            |
  | Produces: [macro_regime_brief] (schema: macro_regime_report)                            |
  | Downstream Hints: swing-opportunity-daily, monthly-performance-review                    |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 2: Detect Hot Themes + Sector Rotation                                             |
  | Skill: theme-detector                                                                   |
  | Consumes: [macro_regime_brief]                                                          |
  | Produces: [hot_themes] (schema: screen_candidate)                                       |
  | Downstream Hints: swing-opportunity-daily                                               |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 3: Scan News + Catalyst Landscape [OPTIONAL]                                       |
  | Skill: market-news-analyst                                                              |
  | Consumes: [hot_themes]                                                                  |
  | Produces: [catalyst_news_brief] (schema: scenario_analysis)                             |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 4: Synthesize Ranked Hypothesis Cards                                              |
  | Skill: trade-hypothesis-ideator                                                         |
  | Consumes: [macro_regime_brief], [hot_themes], [catalyst_news_brief]                     |
  | Produces: [hypothesis_cards] (schema: trade_thesis)                                     |
  |                                                                                         |
  | [DECISION GATE 1 — Multi-Layer Alignment & Consensus Gap]:                             |
  | • Layer 1 (Macro) must align with Layer 2 (Theme).                                      |
  | • "What is priced in?": Is the risk/reward skew still favorable?                       |
  | • REJECT: Discard any card where the consensus gap is unclear or already fully priced.   |
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 5: Apply Risk-Based Sizing to Hypothesis Cards                                     |
  | Skill: position-sizer                                                                   |
  | Consumes: [hypothesis_cards]                                                            |
  | Produces: [sized_hypotheses] (schema: position_sizing_plan)                             |
  | Enforces portfolio risk caps (per-position %, sector concentration limits, stop distance)|
  +-------------------------------------------+---------------------------------------------+
                                              |
                                              v
  +-----------------------------------------------------------------------------------------+
  | Step 6: Persist as IDEA / ENTRY_READY Entries                                           |
  | Skill: trader-memory-core                                                               |
  | Consumes: [hypothesis_cards], [sized_hypotheses]                                        |
  | Produces: [opportunity_journal_entries] (schema: journal_entry)                         |
  |                                                                                         |
  | [DECISION GATE 2 — Lifecycle Gate Promotion]:                                           |
  | • ENTRY_READY: Trigger criteria met, sized, stop/kill defined, ready for human sign-off.|
  | • IDEA: Thesis valid but awaiting price confirmation or catalyst timing.               |
  | • REJECTED: Filtered out due to risk cap, unfavorable pricing, or invalid kill criteria. |
  +-----------------------------------------------------------------------------------------+
```

---

## 5. Artifacts Catalog

| Artifact ID | Schema ID | Step | Required | Downstream Consumers | Description |
| :--- | :--- | :---: | :---: | :--- | :--- |
| `macro_regime_brief` | `macro_regime_report` | 1 | **Yes** | Steps 2, 4, `swing-opportunity-daily`, `monthly-performance-review` | Macro environment overview (liquidity, growth, inflation, rates). |
| `hot_themes` | `screen_candidate` | 2 | **Yes** | Steps 3, 4, `swing-opportunity-daily` | Outperforming thematic clusters and sector rotation leaders. |
| `catalyst_news_brief` | `scenario_analysis` | 3 | No | Step 4 | Specific corporate, regulatory, or earnings event catalysts. |
| `hypothesis_cards` | `trade_thesis` | 4 | **Yes** | Step 5, 6, `swing-opportunity-daily`, `trade-memory-loop` | Ranked thesis cards with catalyst, expression, and kill criteria. |
| `sized_hypotheses` | `position_sizing_plan` | 5 | **Yes** | Step 6 | Risk-budgeted share/contract sizing with stop-loss bounds. |
| `opportunity_journal_entries` | `journal_entry` | 6 | **Yes** | `trade-memory-loop`, `monthly-performance-review` | Permanent journal log of vetted daily opportunities in `trader-memory-core`. |

---

## 6. Critical Review Principles & Anti-Footguns

1. **Pre-Flight Regime Consistency Check**: The macro regime brief in Step 1 must **never** contradict the active `exposure_decision` from `market-regime-daily`.
2. **Explicit Kill Criteria Mandatory**: Every approved card must explicitly state what market event, price action, or fundamental change invalidates the thesis. No thesis without a kill switch.
3. **Strict Forex Quarantine**: Forex outputs are purely for global macro research (`research_only: true`). No automated or discretionary routing to broker execution channels.
4. **Explicit Lifecycle Sign-Off**: Promotion from `IDEA` to `ENTRY_READY` requires explicit human review against portfolio risk caps. No trade moves to `ACTIVE` without a real broker fill.
