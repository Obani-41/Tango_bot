# Portfolio & Trading Execution Routines Suite
## Standard Operating Procedures & Automated Workflows

This directory houses the registered trading, portfolio governance, and investment workflow definitions. Each routine adheres to `schema_version: 1` and defines exact prerequisites, steps, required/optional skill dependencies, decision gates, and manual review constraints.

---

## 1. Registered Workflows Matrix

| Routine ID | Display Name (JP) | Cadence | Est. Time | API Profile | Target Scope |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **`multi-asset-opportunity-daily`** | マルチアセット投資機会の日次確認 | **Daily** | 45m | `mixed` | Top-down macro, hot themes, news catalyst scan, ranked hypothesis cards |
| **`swing-opportunity-daily`** | スイング取引機会の日次確認 | **Daily** | 40m | `fmp-required` | Regime-gated multi-screener swing scan (VCP, MB, EH, CANSLIM), weekly validation, discipline gate |
| **`stockbee-ep-daily`** | Stockbee EP日次確認 | **Daily** | 40m | `mixed` | Day 1 Episodic Pivot triage (Actionable Day 1, Delayed EP, PEAD handoff) |
| **`stockbee-20pct-study-daily`** | Stockbee 20%値動き日次研究 | **Daily** | 30m | `mixed` | Daily study of +20% / -20% movers, catalyst taxonomy, model book building |
| **`stockbee-fluency-loop`** | Stockbeeセットアップ習熟ループ | **Daily** | 20m | `no-api-basic` | Ingest momentum burst candidates, track 3d/5d outcomes, update model book |
| **`shapiro-contrarian`** | Shapiro式COT逆張り | **Weekly** | 60m | `fmp-required` | 3-factor positioning fade (COT extreme + news failure + weekly reversal) for ~65 futures |
| **`core-portfolio-weekly`** | コア・ポートフォリオ週次レビュー | **Weekly** | 60m | `alpaca-required` | Complete brokerage holding review, position reconciliation, rebalance plan |
| **`kanchi-dividend-weekly`** | Kanchi式配当銘柄の週次選定 | **Weekly** | 60m | `mixed` | 5-step fundamental underwriting & thesis registration for **new** US dividend ideas |
| **`portfolio-holdings-review`** | オフライン保有配分レビュー | **Weekly** | 15m | `no-api-basic` | Zero-credential offline check of local USD CSV or Alpaca JSON snapshot |
| **`monthly-performance-review`** | 月次パフォーマンスレビュー | **Monthly**| 90m | `no-api-basic` | Retrospective postmortem, coaching, rule evolution, Plan-Trade-Review loop |
| **`strategy-research-pipeline`** | 戦略リサーチパイプライン | **Ad-hoc** | 60m | `no-api-basic` | Offline parquet research, dated deterministic hint extraction, backtest audit |

---

## 2. Integrated Multi-Cadence Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                       DAILY CADENCE DESKS                                       │
├───────────────────────┬────────────────────────┬───────────────────┬────────────────┬───────────┤
│  multi-asset-opp-     │   swing-opportunity-   │ stockbee-ep-daily │ stockbee-20pct │ stockbee- │
│       daily           │        daily           │ (Day 1 Catalyst   │  study-daily   │  fluency  │
│ (Macro & Themes)      │ (Regime-Gated Swing)   │  Triage)          │ (+20% Movers)  │  (Model)  │
└───────────┬───────────┴───────────┬────────────┴─────────┬─────────┴────────┬───────┴─────┬─────┘
            │                       │                      │                  │             │
            ▼                       ▼                      ▼                  ▼             ▼
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                     WEEKLY CADENCE DESKS                                        │
├───────────────────────┬────────────────────────┬────────────────────────────────────────────────┤
│  shapiro-contrarian   │ kanchi-dividend-weekly │             core-portfolio-weekly              │
│  (CFTC Futures COT    │ (Sourcing & Under-     │        (Maintaining & Rebalancing              │
│   Crowding Fade)      │  writing NEW Equities) │         Existing Holdings)                     │
│          │            │           │            │                       │                        │
│          │            │           │            │        [Offline Alternative for Audit]         │
│          │            │           │            │           portfolio-holdings-review            │
└──────────┼────────────┴───────────┼────────────┴───────────────────────┬────────────────────────┘
           │                        │                                    │
           ▼                        ▼                                    ▼
   [Futures Contracts]     [Equity/ETF Ideas]                     [Broker Rebalances]
   (IDEA / ENTRY_READY)   (IDEA / ENTRY_READY)                  (Manual Execution Only)
           │                        │                                    │
           ├────────────────────────┴─────────────────┬──────────────────┘
           │                                          │
           ▼                                          ▼
┌──────────────────────────────┐      ┌──────────────────────────────┐
│  strategy-research-pipeline  │      │  monthly-performance-review  │
│  (Ad-hoc Quantitative Edge   │◄────►│ (Closes Plan-Trade-Review    │
│   Research & Backtest Audit) │      │  Loop & Operating Rules)     │
└──────────────────────────────┘      └──────────────────────────────┘
```

---

## 3. Directory Layout

```
/home/user/skills/routines/
├── README.md                              # This master index
├── multi-asset-opportunity-daily.yaml     # Daily multi-asset opportunity scan specification
├── multi-asset-opportunity-daily/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── swing-opportunity-daily.yaml           # Daily regime-gated swing trading specification
├── swing-opportunity-daily/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── stockbee-ep-daily.yaml                 # Daily Stockbee Episodic Pivot triage specification
├── stockbee-ep-daily/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── stockbee-20pct-study-daily.yaml        # Daily Stockbee +20% mover study specification
├── stockbee-20pct-study-daily/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── stockbee-fluency-loop.yaml             # Daily Stockbee setup fluency loop specification
├── stockbee-fluency-loop/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── shapiro-contrarian.yaml                # Shapiro CFTC futures contrarian fade specification
├── shapiro-contrarian/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── core-portfolio-weekly.yaml             # Core portfolio weekly review specification
├── core-portfolio-weekly/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── kanchi-dividend-weekly.yaml            # Kanchi 5-step dividend underwriting specification
├── kanchi-dividend-weekly/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── portfolio-holdings-review.yaml         # Offline zero-credential CSV review specification
├── portfolio-holdings-review/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── monthly-performance-review.yaml        # Monthly postmortem & rule evolution specification
├── monthly-performance-review/
│   └── SKILL_SPECIFICATION.md             # In-depth architectural guide
├── strategy-research-pipeline.yaml        # Ad-hoc offline quantitative strategy research specification
└── strategy-research-pipeline/
    └── SKILL_SPECIFICATION.md             # In-depth architectural guide
```
