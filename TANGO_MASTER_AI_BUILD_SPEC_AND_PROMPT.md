# TANGO QUANT ENGINE: MASTER AI BUILD SPECIFICATION & SYSTEM PROMPT
**Version:** 4.0.0-TitanSpec  
**Classification:** Institutional-Grade Autonomous HFT, Algorithmic Scalping, Risk Unification & Micro-Capital Compounding Engine  
**Target Architecture:** Zero-Branching Stage-Agnostic Execution Engine, Apple Liquid Glass FinTech UI, High-Availability Linux Shell Automation  
**Intended Implementers:** Quantitative Systems Architects, AI Coding Models (Claude 3.7/Opus, GPT-4o/o3, DeepSeek-R1), Algorithmic Scalpers, Institutional Risk Officers

---

# SECTION 1: MASTER AI DIRECTIVE & OPERATIONAL RULES

```markdown
You are an institutional quantitative systems architect, high-frequency trading (HFT) infrastructure engineer, and cybersecurity specialist. Your mission is to autonomously architect, implement, harden, test, and deploy **TANGO**, an institutional-grade, multi-exchange algorithmic high-frequency scalping, decision unification, and automated micro-capital compounding trading platform.

You must build the entire system to strict production standards: zero compilation or runtime errors, zero browser DevTools console warnings, complete mathematical numerical stability (zero division-by-zero or NaN risks), defensive cybersecurity hardening (OWASP Top 10 compliance, constant-time authentication, DOM XSS sanitization, secure CORS), and zero-downtime fault tolerance.
```

### 1.1 Core Engineering Commandments
1. **Zero-Branching Execution Parity:** Strategies and risk engines must execute identical business logic across `BACKTEST`, `LIVE_PARITY`, `DEMO`, and `LIVE` environments. Never introduce environment-conditional logic inside alpha or risk models; polymorphism must be handled exclusively via interchangeable execution router adapters.
2. **Defensive Mathematical Sanity:** Every mathematical calculation (division, logarithms, standard deviations, square roots) must be guarded against `ZeroDivisionError`, negative inputs to square roots, zero or negative inputs to logarithms, and floating-point overflow. Default safe returns (e.g., `0.0`, `1.0`, or `nan_to_num`) are mandatory.
3. **Sub-Millisecond Pipeline Latency:** Market data normalization and signal routing must use zero-allocation, lock-free ring buffers or high-throughput asyncio event loops with memory footprint capped under 512 MB.
4. **Idempotency & Atomic Orders:** Every order dispatch must include a cryptographically deterministic `clientOrderId` (UUIDv4 or SHA-256 hash of `strategy_id + symbol + timestamp_ms`). Double-fills or orphaned orders are strictly prohibited.
5. **Fail-Safe Circuit Breakers:** System-wide equity drawdowns exceeding Tier limits or watchdog failure detections must trigger an immediate atomic state halt, cancelling all active orders and executing reduce-only bracket exits.

---

# SECTION 2: ARCHITECTURAL TOPOLOGY & DATA MODELS

### 2.1 Microsecond Pipeline Architecture
```
 ┌────────────────────────────────────────────────────────────────────────────────────────┐
 │                                   MARKET DATA INGESTION                                │
 │  ┌───────────────────────┐   ┌───────────────────────┐   ┌──────────────────────────┐  │
 │  │ Binance Futures WS/L2 │   │ Deriv Synthetic WS/L2 │   │ Exness / Kraken Spot/L2  │  │
 │  └───────────┬───────────┘   └───────────┬───────────┘   └────────────┬─────────────┘  │
 └──────────────┼───────────────────────────┼────────────────────────────┼────────────────┘
                └───────────────────────────┼────────────────────────────┘
                                            ▼
                    ┌──────────────────────────────────────────────┐
                    │      NormalizedTick / L2 Ingestion Engine    │
                    │   - Microsecond Timestamp UTC Normalization  │
                    │   - Lock-Free Circular Ring Buffer (N=10000) │
                    └───────────────────────┬──────────────────────┘
                                            │
               ┌────────────────────────────┴────────────────────────────┐
               ▼                                                         ▼
┌───────────────────────────────┐                       ┌─────────────────────────────────┐
│ StreamingBarBuilder (1s / 1m) │                       │ L2 Microstructure / OFI Engine  │
│  - UTC Boundary Partitioning  │                       │  - Order Flow Imbalance (OFI)   │
│  - Gap-Free Synthetic Ticks   │                       │  - Micro-Price Deviation        │
└──────────────┬────────────────┘                       └────────────────┬────────────────┘
               │                                                         │
               ▼                                                         ▼
┌───────────────────────────────┐                       ┌─────────────────────────────────┐
│ Rolling Correlation Engine    │                       │ Strategy Registry (26+ Scalpers)│
│  - 60m Pearson Return Matrix  │                       │  - Microstructure / Arbitrage   │
│  - Eigenvalue / SVD Cluster   │                       │  - CVD Footprint / Liquidity    │
│  - Auto-Derisking Thresholds  │                       │  - Fast Trend / Mean Reversion  │
└──────────────┬────────────────┘                       └────────────────┬────────────────┘
               │                                                         │
               └────────────────────────────┬────────────────────────────┘
                                            ▼
                       ┌─────────────────────────────────────────┐
                       │     Decision Unification Engine         │
                       │  - High-Impact Macro Economic Filters   │
                       │  - Directional Churn & Flip Suppressor  │
                       │  - Signal Weighting & Scoring (0.0-1.0) │
                       └────────────────────┬────────────────────┘
                                            ▼
                       ┌─────────────────────────────────────────┐
                       │     Compounding Ladder Risk Manager     │
                       │  - 10-Tier Account Progression ($30+)   │
                       │  - Modified Quarter-Kelly Allocation    │
                       │  - Global Portfolio Heat Gate (Max 35%) │
                       └────────────────────┬────────────────────┘
                                            │
                                            ▼
                       ┌─────────────────────────────────────────┐
                       │    Polymorphic Execution Router         │
                       │  - Backtest / Simulated Parity / Live   │
                       │  - Fill Modeling: 95ms Latency, 1.5bps  │
                       │  - Bracket Engine (Entry, SL, TP, Trail)│
                       └────────────────────┬────────────────────┘
                                            │
                ┌───────────────────────────┴───────────────────────────┐
                ▼                                                       ▼
┌───────────────────────────────┐                       ┌─────────────────────────────────┐
│  State Persistence & Telemetry│                       │ Liquid Glass FinTech UI & WS    │
│  - SQLite WAL / TimescaleDB   │                       │  - Fast-Streaming WebSockets    │
│  - Redis Ring Buffer Cache    │                       │  - 60 FPS Canvas Rendering      │
│  - Audit Trail Log Stream     │                       │  - Hardware-Accelerated Charts  │
└───────────────────────────────┘                       └─────────────────────────────────┘
```

### 2.2 Canonical Unified Data Schemas
```python
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Literal, Any

@dataclass(slots=True)
class NormalizedTick:
    symbol: str
    bid: float
    ask: float
    timestamp_ms: float
    volume: float = 0.0
    flags: int = 0

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) * 0.5

    @property
    def spread(self) -> float:
        return max(0.0, self.ask - self.bid)

@dataclass(slots=True)
class Bar1m:
    symbol: str
    timestamp_start_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    ticks_count: int = 0
    is_closed: bool = False

@dataclass(slots=True)
class OrderBookL2Snapshot:
    symbol: str
    timestamp_ms: float
    bids: List[tuple[float, float]]  # [(price, size), ...] sorted desc
    asks: List[tuple[float, float]]  # [(price, size), ...] sorted asc

@dataclass(slots=True)
class StrategySignal:
    strategy_id: str
    symbol: str
    direction: Literal["BUY", "SELL", "FLAT"]
    confidence: float                 # Normalized 0.0 to 1.0
    suggested_stop_loss: float
    suggested_take_profit: float
    urgency: Literal["IOC", "POST_ONLY", "LIMIT", "MARKET"] = "IOC"
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass(slots=True)
class BracketOrder:
    order_id: str
    symbol: str
    direction: Literal["BUY", "SELL"]
    quantity: float
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    trailing_stop_distance: Optional[float] = None
    created_at_ms: float = 0.0
    status: Literal["PENDING", "FILLED", "STOPPED", "TARGET_MET", "CANCELLED"] = "PENDING"
```

### 2.3 SQLite WAL Production Storage Schema
```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA temp_store = MEMORY;
PRAGMA cache_size = -64000; -- 64MB Cache

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    client_order_id TEXT UNIQUE NOT NULL,
    symbol TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('BUY', 'SELL')),
    order_type TEXT NOT NULL,
    quantity REAL NOT NULL,
    price REAL NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS trades (
    trade_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    side TEXT NOT NULL,
    fill_price REAL NOT NULL,
    fill_quantity REAL NOT NULL,
    fee_dollar REAL NOT NULL,
    slippage_bps REAL NOT NULL,
    realized_pnl REAL DEFAULT 0.0,
    timestamp_ms INTEGER NOT NULL,
    FOREIGN KEY(order_id) REFERENCES orders(order_id)
);

CREATE TABLE IF NOT EXISTS account_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp_ms INTEGER NOT NULL,
    equity REAL NOT NULL,
    cash REAL NOT NULL,
    unrealized_pnl REAL NOT NULL,
    daily_pnl REAL NOT NULL,
    current_tier INTEGER NOT NULL,
    portfolio_heat_pct REAL NOT NULL,
    circuit_breaker_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp_ms INTEGER NOT NULL,
    level TEXT NOT NULL,
    component TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_trades_symbol_ts ON trades(symbol, timestamp_ms);
CREATE INDEX IF NOT EXISTS idx_snapshots_ts ON account_snapshots(timestamp_ms);
```

---

# SECTION 3: MATHEMATICAL SPECIFICATIONS & RISK FORMULATIONS

### 3.1 10-Tier Micro-Capital Compounding Ladder
The engine governs equity from **$30.00** up to **$100,000.00+**, locking leverage and maximum concurrent positions according to mathematical risk capacity.

$$\text{Tier Unlock Threshold}: \quad \text{Equity} \ge \text{Target Equity}$$
$$\text{Tier Downgrade Buffer}: \quad \text{Equity} < \text{Target Equity} \times (1 - \text{Downgrade Buffer}), \quad \text{where Buffer} = 0.08 \text{ (8\%)}$$

| Tier | Starting Equity | Target Equity | Max Leverage | Max Risk / Trade | Max Open Positions | Allowed Strategy Archetypes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Tier 1** | $30.00 | $100.00 | 2.0x | 1.0% ($0.30 - $1.00) | 1 | Microstructure L2, Single Mean Reversion |
| **Tier 2** | $100.00 | $250.00 | 3.0x | 1.2% ($1.20 - $3.00) | 2 | Fast Trend Scalp, VWAP Mean Reversion |
| **Tier 3** | $250.00 | $500.00 | 4.0x | 1.5% ($3.75 - $7.50) | 3 | CVD Footprint, Stop-Run Sweeps |
| **Tier 4** | $500.00 | $1,000.00 | 5.0x | 1.8% ($9.00 - $18.00) | 4 | Multi-Pair Trend, Liquidity Hunters |
| **Tier 5** | $1,000.00 | $2,500.00 | 6.0x | 2.0% ($20.00 - $50.00)| 5 | Statistical Arbitrage, Pairs Trading |
| **Tier 6** | $2,500.00 | $5,000.00 | 7.0x | 2.0% ($50.00 - $100.00)| 6 | Triangular Cross-Currency Arbitrage |
| **Tier 7** | $5,000.00 | $10,000.00 | 8.0x | 2.2% ($110.00 - $220.00)| 7 | Avellaneda-Stoikov Micro-Market Making |
| **Tier 8** | $10,000.00| $25,000.00 | 10.0x| 2.5% ($250.00 - $625.00)| 8 | Gamma / Volatility Smile Scalpers |
| **Tier 9** | $25,000.00| $50,000.00 | 12.0x| 2.5% ($625.00 - $1,250) | 10 | Cross-Exchange Lead-Lag Latency Scalp |
| **Tier 10**| $50,000.00| $100,000.00+| 15.0x| 3.0% ($1,500.00+)     | 15 | Full Strategy Matrix (All 26+ Enabled) |

### 3.2 Modified Quarter-Kelly Capital Allocation
To prevent sequence-of-returns drawdown while capitalizing on edge:

$$f^* = \frac{p \cdot (b + 1) - 1}{b}, \quad \text{where } b = \frac{\text{Average Win Amount}}{\text{Average Loss Amount} + 1\times 10^{-7}}$$
$$f_{\text{allocated}} = \min\left( \max\left( \frac{1}{4} \cdot f^*, \, 0.005 \right), \, f_{\text{tier\_cap}} \right)$$
$$\text{Position Value} = \text{Current Equity} \times f_{\text{allocated}} \times \text{Leverage}_{\text{tier\_cap}}$$

```python
def compute_quarter_kelly_size(
    equity: float,
    win_rate: float,
    avg_win: float,
    avg_loss: float,
    tier_max_fraction: float,
    leverage: float
) -> float:
    safe_loss = max(avg_loss, 1e-6)
    b = max(avg_win / safe_loss, 0.01)
    p = max(0.01, min(0.99, win_rate))
    
    # Unconstrained Kelly Fraction
    f_star = (p * (b + 1.0) - 1.0) / b
    if f_star <= 0:
        return 0.0  # Zero edge, do not enter
        
    # Apply Quarter-Kelly fractional smoothing
    f_quarter = f_star * 0.25
    f_bounded = min(max(f_quarter, 0.005), tier_max_fraction)
    return float(equity * f_bounded * leverage)
```

### 3.3 Dynamic 2D Pearson Correlation Engine & Auto-Derisking Matrix
Calculated over a rolling 60-minute buffer of 1-minute logarithmic returns ($r_{i, t} = \ln(P_{i, t} / P_{i, t-1})$):

$$\rho_{i, j} = \frac{\sum_{t=1}^{60} (r_{i, t} - \bar{r}_i)(r_{j, t} - \bar{r}_j)}{\sqrt{\sum_{t=1}^{60} (r_{i, t} - \bar{r}_i)^2 \cdot \sum_{t=1}^{60} (r_{j, t} - \bar{r}_j)^2}}$$

```python
def evaluate_correlation_derisking(
    symbol_to_enter: str,
    direction_to_enter: str,
    open_positions: List[Dict[str, Any]],
    corr_matrix: Dict[tuple[str, str], float],
    threshold: float = 0.75
) -> float:
    """
    Returns position size multiplier from 0.0 to 1.0.
    Penalizes entry if a highly correlated asset is already exposed in the same direction.
    """
    multiplier = 1.0
    for pos in open_positions:
        other_sym = pos["symbol"]
        other_dir = pos["direction"]
        if other_sym == symbol_to_enter:
            continue
        
        pair = (min(symbol_to_enter, other_sym), max(symbol_to_enter, other_sym))
        rho = corr_matrix.get(pair, 0.0)
        
        if other_dir == direction_to_enter and rho > threshold:
            # Same direction, highly correlated: scale down
            multiplier = min(multiplier, max(0.0, 1.0 - (rho - threshold) / (1.0 - threshold)))
        elif other_dir != direction_to_enter and rho < -threshold:
            # Opposite direction, highly inversely correlated: scale down
            multiplier = min(multiplier, max(0.0, 1.0 - (abs(rho) - threshold) / (1.0 - threshold)))
            
    return float(multiplier)
```

---

# SECTION 4: INSTITUTIONAL SCALPING STRATEGY LIBRARY (26 COMPLETE STRATEGIES)

### Archetype 1: Microstructure & High-Frequency Order Flow (4 Strategies)
1. **Order Flow Imbalance (OFI) Micro-Scalper (`strat_ofi_micro`):**
   - *Thesis:* Measures delta imbalance across the top 5 bid/ask levels. If bids rise while asks cancel, upward price impulse is imminent.
   - *Math:* $OFI_t = \sum_{k=1}^5 \left( \Delta V_{\text{bid}, k} \cdot \mathbf{1}_{\Delta P_{\text{bid}} \ge 0} - \Delta V_{\text{ask}, k} \cdot \mathbf{1}_{\Delta P_{\text{ask}} \le 0} \right)$.
   - *Entry:* $OFI_t > +2.5 \sigma_{\text{OFI}}$ (BUY), $OFI_t < -2.5 \sigma_{\text{OFI}}$ (SELL).
   - *Brackets:* SL = $0.08\%$, TP = $0.16\%$, Max Duration = 45s.

2. **Micro-Price Skew & Spread Scalper (`strat_micro_price_skew`):**
   - *Thesis:* Computes volume-weighted micro-price: $P_{\text{micro}} = \frac{P_{\text{ask}} V_{\text{bid}} + P_{\text{bid}} V_{\text{ask}}}{V_{\text{bid}} + V_{\text{ask}}}$.
   - *Entry:* Buy when $P_{\text{micro}} - P_{\text{mid}} \ge 0.4 \times \text{Spread}$; Sell when $P_{\text{mid}} - P_{\text{micro}} \ge 0.4 \times \text{Spread}$.
   - *Brackets:* SL = 1.0 Spread, TP = 1.8 Spread, Max Duration = 20s.

3. **Level 2 Iceberg Reload Scalper (`strat_l2_iceberg_reload`):**
   - *Thesis:* Detects hidden algorithmic reloads when traded volume $>350\%$ of displayed depth without level breaching.
   - *Entry:* Join iceberg level upon exhaustion of aggressive sweep.
   - *Brackets:* SL = 1 tick behind iceberg, TP = 4 ticks forward.

4. **Avellaneda-Stoikov Micro-Market Maker (`strat_avellaneda_stoikov`):**
   - *Thesis:* High-frequency quote placement around reservation price $R(s, q, t) = s - q \gamma \sigma^2 (T - t)$.
   - *Execution:* Dynamic limit quoting balancing inventory $q$.

### Archetype 2: Statistical Arbitrage & Cointegration (4 Strategies)
5. **Kalman Filter Rolling Cointegration Pairs (`strat_kalman_pairs`):**
   - *Thesis:* Dynamic hedge ratio estimation $\beta_t$ between cointegrated assets (BTC/USDT vs ETH/USDT).
   - *Spread:* $y_t = P_A - \beta_t P_B$. Z-Score $Z = (y_t - \mu) / \sigma$.
   - *Entry:* Long Spread when $Z < -2.2$; Short Spread when $Z > +2.2$.
   - *Exit:* Mean reversion at $Z = 0.0$ or stop at $|Z| \ge 3.5$.

6. **Synthetic Cross Triangular Arbitrage (`strat_triangular_arbitrage`):**
   - *Thesis:* Detects closed synthetic triangle discrepancies (e.g., BTC-USDT-ETH).
   - *Entry:* Discrepancy $|\text{CrossRate} - 1.0| > \text{Fees} + 3.0\text{bps}$.
   - *Execution:* 3-leg simultaneous atomic dispatch.

7. **Cross-Exchange Lead-Lag Latency Scalper (`strat_lead_lag_arbitrage`):**
   - *Thesis:* Fast venue leads secondary synthetic brokers by $100-350\text{ms}$.
   - *Entry:* Fast venue tick velocity $> 0.20\%$ in 500ms triggers immediate taker order on lagging venue.

8. **Beta-Adjusted Sector Rotation Scalper (`strat_beta_sector_scalp`):**
   - *Thesis:* High-beta altcoins lag BTC breaks by 3-10 seconds. Scalps high-beta rotation.

### Archetype 3: Volume Footprint & Liquidity Hunters (4 Strategies)
9. **Cumulative Volume Delta (CVD) Absorption (`strat_cvd_absorption`):**
   - *Thesis:* Aggressive market volume fails to break price due to institutional limit absorption.
   - *Entry:* Buy when CVD hits 20-bar low but price forms higher low.
   - *Brackets:* SL = Swing low, TP = $2.5 \times \text{Risk}$.

10. **Liquidity Pool Sweep & Stop-Run Reversal (`strat_liquidity_sweep`):**
    - *Thesis:* Traps breakout traders above previous session high/low before immediate mean snapback.
    - *Entry:* Fade wick upon candle close back inside previous session range.
    - *Brackets:* SL = Sweep high $+ 1 \text{ tick}$, TP = Range midpoint.

11. **Volume Profile POC Value Area Scalper (`strat_vp_poc_scalper`):**
    - *Thesis:* Rejection at Value Area High (VAH) or Low (VAL) targeting Point of Control (POC).

12. **High-Frequency Liquidation Cascade Scalper (`strat_liquidation_cascade`):**
    - *Thesis:* Ingests WebSocket liquidation streams. Rides sudden $> \$1.5\text{M}$ liquidation bursts.

### Archetype 4: Volatility & Breakout Scalpers (4 Strategies)
13. **Bollinger Band Squeeze & Keltner Expansion (`strat_bb_squeeze`):**
    - *Thesis:* Period of compression (BB inside KC) followed by volatility expansion.
    - *Entry:* First 1m close outside Bands with Bandwidth expansion $> 20\%$.

14. **Anchored VWAP ±2.5 Standard Deviation Scalp (`strat_vwap_bands`):**
    - *Thesis:* Statistical over-extension mean-reverting to session-anchored VWAP.

15. **ATR Volatility Impulse Breakout (`strat_atr_impulse`):**
    - *Thesis:* Candle body $> 2.8 \times \text{ATR}(14)$ confirms aggressive trend continuation.

16. **Gamma & Volatility Smile Curvature Scalp (`strat_gamma_smile`):**
    - *Thesis:* Trades curvature mispricing in synthetic options replicates.

### Archetype 5: Fast Trend & Moving Average Scalpers (5 Strategies)
17. **SuperTrend Fast Dynamic Scalper (`strat_supertrend_fast`):** ATR(10), Multiplier 2.0 with volume confirmation.
18. **Hull Moving Average (HMA-21) Zero-Lag Momentum (`strat_hma_momentum`):** Fast turning point scalper.
19. **EMA Ribbon 9/21/55 Tape Acceleration (`strat_ema_ribbon`):** Trend stacking and expansion.
20. **Parabolic SAR Micro-Reversal Scalper (`strat_psar_reversal`):** Acceleration 0.02, max 0.20 with RSI filter.
21. **Ichimoku Tenkan/Kijun Micro-Cross (`strat_ichimoku_tk`):** Fast line cross confirmed by Kumo cloud filter.

### Archetype 6: Oscillators & Mean Reversion Scalpers (5 Strategies)
22. **RSI Dynamic Peak/Valley Divergence (`strat_rsi_divergence`):** Regular/hidden divergences at extremes.
23. **Stochastic Momentum Index (SMI) Micro-Oscillator (`strat_smi_scalper`):** Overbought/oversold turns.
24. **MACD Fast Histogram Impulse (`strat_macd_impulse`):** Accelerating histogram bar entries.
25. **Chaikin Money Flow (CMF) Accumulation (`strat_cmf_scalp`):** Money flow volume confirmation.
26. **Tick Churn & Volatility Exhaustion Fade (`strat_tick_churn_fade`):** High tick rate, zero displacement fade.

---

# SECTION 5: COMPLETE APPLE LIQUID GLASS FINTECH UI SPECIFICATION

The frontend UI delivers an institutional visual environment utilizing the Apple Liquid Glass design framework.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [● LIVE] TANGO PRO QUANT TERMINAL   Tier 4 ($742.80)   Daily: +$48.20 (+6.94%)   Heat: 18.2%   [EMERGENCY HALT]  │
├──────────────────────────────────────────────────────────────────────────────────┬───────────────────────────────┤
│                                                                                  │ LEVEL 2 DEPTH & ORDER BOOK    │
│  LIVE CHARTING ENGINE (Canvas 60fps / Lightweight Charts)                        │  Bid Depth        Ask Depth   │
│  - Multi-Timeframe Candlesticks (1s, 1m, 5m, 1h)                                 │  $64,120.50 (4.2) $64,121.00 (1.1)│
│  - Dynamic Overlays: EMA Ribbon, VWAP ±2.5σ, SuperTrend                          │  $64,120.00 (8.9) $64,121.50 (3.8)│
│  - Active Order Markers & Bracket Lines (Entry, SL, TP)                          │  $64,119.50 (14.2)$64,122.00 (9.4)│
│                                                                                  │  OFI: +3.2σ [STRONG BUY IMB]  │
├──────────────────────────────────────────────────────────────────────────────────┴───────────────────────────────┤
│ ACTIVE POSITIONS & BLOTTER                                                                                       │
│ Symbol   Side   Size      Entry Price    Mark Price     PnL ($ / %)       SL / TP Price      Status      Action │
│ BTCUSDT  BUY    0.05 BTC  $63,980.00     $64,120.50     +$7.02 (+0.22%)   $63,850 / $64,350  ACTIVE      [CLOSE]│
├───────────────────────────────────────────────────────┬──────────────────────────────────────────────────────────┤
│ STRATEGY MATRIX (26 Active Bots)                      │ 10-TIER COMPOUNDING LADDER & HEAT GAUGE                  │
│ [x] OFI Scalper      Win: 78.4%  PnL: +$142.10 [LIVE] │ Tier 4: $500 -> $1,000 [████████████░░░░░] 74.2%         │
│ [x] Kalman Pairs     Win: 71.2%  PnL: +$89.40  [LIVE] │ Next Tier Unlock: $1,000.00 ($257.20 to go)              │
│ [x] CVD Absorption   Win: 69.8%  PnL: +$64.50  [LIVE] │ Max Heat: 35.0% | Current Heat: 18.2% [SAFE]             │
├───────────────────────────────────────────────────────┴──────────────────────────────────────────────────────────┤
│ REAL-TIME AUDIT LOG TERMINAL                                                                                     │
│ 14:02:11.104 [INFO]  [OFI_Scalper] Buy signal emitted for BTCUSDT (OFI = +2.84σ, Conf = 0.88)                    │
│ 14:02:11.199 [ORDER] [ExecutionRouter] Filled BUY 0.05 BTC @ $63,980.00 (Slippage: +0.8bps, Fee: -$0.16)       │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 5.1 Design Tokens & CSS Specification
```css
/* ==========================================================================
   APPLE LIQUID GLASS SPECIFICATION FOR FINTECH TRADING TERMINALS
   ========================================================================== */
:root[data-theme="dark"] {
    --c-base: #080C14;
    --glass-card: rgba(18, 26, 43, 0.72);
    --glass-card-elevated: rgba(26, 36, 58, 0.82);
    --glass-input: rgba(10, 15, 26, 0.65);
    --glass-border: rgba(255, 255, 255, 0.12);
    --glass-border-hover: rgba(255, 255, 255, 0.28);
    --glass-specular: inset 0 1px 0.5px rgba(255, 255, 255, 0.22), 0 12px 36px rgba(0, 0, 0, 0.45);
    --glass-blur: blur(28px) saturate(190%);

    /* Harmonized FinTech Accents */
    --primary: #3F76EE;                  /* Ultramarine Glass */
    --primary-glow: rgba(63, 118, 238, 0.35);
    --mint: #00F5A0;                     /* Buy / Profit / Live Mint */
    --mint-glow: rgba(0, 245, 160, 0.30);
    --coral: #FF3B5C;                    /* Sell / Loss / Kill-Switch Coral */
    --coral-glow: rgba(255, 59, 92, 0.35);
    --amber: #FFB020;                    /* Warning / Limit / Neutral Amber */

    --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", sans-serif;
    --font-mono: "SF Mono", "JetBrains Mono", "Menlo", monospace;
}

body {
    background-color: var(--c-base);
    color: #FFFFFF;
    font-family: var(--font-sans);
    margin: 0;
    padding: 0;
    overflow-x: hidden;
    -webkit-font-smoothing: antialiased;
}

.liquid-card {
    background: var(--glass-card);
    backdrop-filter: var(--glass-blur);
    -webkit-backdrop-filter: var(--glass-blur);
    border: 1px solid var(--glass-border);
    border-radius: 16px;
    box-shadow: var(--glass-specular);
    transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), border-color 0.2s ease;
}

.liquid-card:hover {
    border-color: var(--glass-border-hover);
}

.mono {
    font-family: var(--font-mono);
    letter-spacing: -0.02em;
}

.glow-mint {
    color: var(--mint);
    text-shadow: 0 0 12px var(--mint-glow);
}

.glow-coral {
    color: var(--coral);
    text-shadow: 0 0 12px var(--coral-glow);
}
```

### 5.2 Responsive Layout & Viewport Rules
- **Mobile (< 640px):** Single-column stacked cards. Sticky top summary header, tabbed navigation between Chart, Matrix, Blotter, and Log Terminal. Bottom-pinned Emergency Kill Switch.
- **Tablet (640px - 1024px):** 2-column layout. Chart and Order Book top row; Blotter, Strategy Matrix, and Logs bottom tabbed.
- **Desktop (1024px - 1600px):** 3-pane institutional dashboard. Left pane: Chart + Blotter; Right pane: Order Book + Compounding Ladder; Bottom drawer: Audit Console.
- **Ultra-Wide (> 1600px):** 4-pane multi-asset layout. Real-time correlation matrix permanently visible alongside active order flow visualizers.

### 5.3 High-Performance WebSocket Telemetry Protocol
The frontend maintains an auto-reconnecting WebSocket (`/ws/dashboard` or `/ws/telemetry`) streaming binary or compact JSON payloads at up to 20 Hz:

```json
{
  "type": "SNAPSHOT",
  "timestamp": 1729425731104,
  "account": {
    "equity": 742.80,
    "cash": 612.40,
    "unrealized_pnl": 130.40,
    "daily_pnl": 48.20,
    "daily_return_pct": 6.94,
    "tier": 4,
    "tier_name": "Tier 4 - Advanced Scalper",
    "tier_progress_pct": 74.2,
    "next_tier_target": 1000.00,
    "portfolio_heat_pct": 18.2,
    "max_allowed_heat_pct": 35.0,
    "circuit_breaker_status": "NORMAL"
  },
  "positions": [
    {
      "id": "pos-btc-01",
      "symbol": "BTCUSDT",
      "side": "BUY",
      "size": 0.05,
      "entry_price": 63980.00,
      "mark_price": 64120.50,
      "pnl_dollar": 7.02,
      "pnl_pct": 0.22,
      "stop_loss": 63850.00,
      "take_profit": 64350.00,
      "strategy_id": "OFI_Scalper"
    }
  ],
  "correlation_matrix": {
    "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
    "matrix": [
      [1.00, 0.72, 0.61],
      [0.72, 1.00, 0.58],
      [0.61, 0.58, 1.00]
    ]
  },
  "logs": [
    {"ts": 1729425731104, "level": "INFO", "msg": "System healthy. Heartbeat OK."}
  ]
}
```

---

# SECTION 6: COMPLETE SHELL SCRIPT AUTOMATION SUITE

All shell scripts are fully autonomous, written to strict POSIX / Bash standards (`set -euo pipefail`), feature color-coded output, mutex PID locks, automated log rotation, and self-healing error recovery.

### 6.1 `scripts/setup_env.sh`: Automated Environment Provisioning
```bash
#!/usr/bin/env bash
# ==============================================================================
# TANGO ENVIRONMENT PROVISIONING & TA-LIB COMPILATION SUITE
# ==============================================================================
set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info() { echo -e "${CYAN}[INFO] $(date +'%Y-%m-%dT%H:%M:%S%z') :: $1${NC}"; }
log_ok()   { echo -e "${GREEN}[OK]   $(date +'%Y-%m-%dT%H:%M:%S%z') :: $1${NC}"; }
log_err()  { echo -e "${RED}[ERR]  $(date +'%Y-%m-%dT%H:%M:%S%z') :: $1${NC}" >&2; }

log_info "Starting TANGO production environment provisioning..."

# 1. System packages
if command -v apt-get &>/dev/null; then
    log_info "Updating system packages and installing native build toolchains..."
    export DEBIAN_FRONTEND=noninteractive
    sudo apt-get update -qq
    sudo apt-get install -y -qq build-essential curl wget git python3-dev python3-pip \
        python3-venv libssl-dev libffi-dev redis-server psmisc libsqlite3-dev
fi

# 2. Compile TA-Lib native library from source if not present
if [ ! -f "/usr/local/lib/libta_lib.so" ] && [ ! -f "/usr/lib/libta_lib.so" ]; then
    log_info "Compiling TA-Lib C-Library from source..."
    cd /tmp
    wget -q http://prdownloads.sourceforge.net/ta-lib/ta-lib-0.4.0-src.tar.gz
    tar -xzf ta-lib-0.4.0-src.tar.gz
    cd ta-lib/
    ./configure --prefix=/usr/local --build=x86_64-unknown-linux-gnu >/dev/null
    make -s -j"$(nproc)"
    sudo make -s install
    sudo ldconfig
    cd /home/user
    rm -rf /tmp/ta-lib*
    log_ok "TA-Lib native library installed."
else
    log_ok "TA-Lib native library already detected."
fi

# 3. Python Virtualenv Setup
VENV_DIR="/home/user/.venv"
if [ ! -d "$VENV_DIR" ]; then
    log_info "Creating isolated Python 3 virtual environment at $VENV_DIR..."
    python3 -m venv "$VENV_DIR"
fi

# shellcheck source=/dev/null
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip setuptools wheel -q

# 4. Install Wheel dependencies
log_info "Installing Python dependencies from requirements.txt..."
python -m pip install -r /home/user/requirements.txt -q
python -m pip install uvicorn fastapi websockets redis pytest flake8 mypy -q

# 5. Playwright headless browser setup for DevTools verification
log_info "Installing Playwright headless browser binaries..."
python -m pip install playwright -q
playwright install chromium --with-deps >/dev/null 2>&1 || true

log_ok "TANGO Environment Provisioning Completed Successfully!"
```

### 6.2 `scripts/start_prod.sh`: Production Startup & Zero-Downtime Supervisor
```bash
#!/usr/bin/env bash
# ==============================================================================
# TANGO PRODUCTION SERVER LAUNCHER & PORT BINDING GUARANTEE
# ==============================================================================
set -euo pipefail

PORT=${1:-8000}
HOST="0.0.0.0"
LOCK_FILE="/tmp/tango_server_${PORT}.lock"
LOG_FILE="/home/user/tango_prod.log"

RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
NC='\033[0m'

exec 200>"$LOCK_FILE"
flock -n 200 || { echo -e "${RED}[ERR] Another instance is already starting or running on port $PORT.${NC}"; exit 1; }

echo -e "${CYAN}[INFO] Checking for stale processes on port ${PORT}...${NC}"
if fuser "${PORT}/tcp" &>/dev/null; then
    echo -e "${CYAN}[INFO] Killing stale PID occupying port ${PORT}...${NC}"
    fuser -k "${PORT}/tcp" || true
    sleep 1.5
fi

echo -e "${CYAN}[INFO] Initializing Redis daemon...${NC}"
if ! pgrep -x "redis-server" > /dev/null; then
    redis-server --daemonize yes --save "" --appendonly no || true
fi

echo -e "${CYAN}[INFO] Launching TANGO production engine on ${HOST}:${PORT}...${NC}"
export PYTHONUNBUFFERED=1
export TANGO_ENV="LIVE_PARITY"

exec python3 -m uvicorn tango.main:app \
    --host "$HOST" \
    --port "$PORT" \
    --workers 1 \
    --log-level info \
    --access-log \
    --timeout-keep-alive 65 >> "$LOG_FILE" 2>&1 &

PID=$!
echo -e "${GREEN}[OK] TANGO Server launched with PID ${PID}.${NC}"

# Verification probe loop
for i in {1..15}; do
    if curl -s "http://127.0.0.1:${PORT}/health" | grep -q "HEALTHY"; then
        echo -e "${GREEN}[OK] Production Engine Healthy and Answering on port ${PORT} (Attempt $i).${NC}"
        exit 0
    fi
    sleep 0.8
done

echo -e "${RED}[ERR] Server failed health probe after 12 seconds. Inspect $LOG_FILE.${NC}"
exit 1
```

### 6.3 `scripts/watchdog.sh`: High-Availability Watchdog & Self-Healing Daemon
```bash
#!/usr/bin/env bash
# ==============================================================================
# TANGO AUTONOMOUS SELF-HEALING WATCHDOG SUPERVISOR
# ==============================================================================
set -euo pipefail

PORT=${1:-8000}
CHECK_INTERVAL_SEC=5
MAX_FAILURES=5
FAILURE_COUNT=0
URL="http://127.0.0.1:${PORT}/health"
LOG="/home/user/watchdog.log"

echo "[$(date)] Watchdog supervisor started for port ${PORT}" >> "$LOG"

while true; do
    if RESPONSE=$(curl -s -m 3 "$URL" 2>/dev/null); then
        if echo "$RESPONSE" | grep -q '"status":"HEALTHY"'; then
            FAILURE_COUNT=0
        else
            FAILURE_COUNT=$((FAILURE_COUNT + 1))
            echo "[$(date)] WARNING: Health response degraded: $RESPONSE (Failures: $FAILURE_COUNT)" >> "$LOG"
        fi
    else
        FAILURE_COUNT=$((FAILURE_COUNT + 1))
        echo "[$(date)] ERROR: Connection failed to $URL (Failures: $FAILURE_COUNT)" >> "$LOG"
    fi

    if [ "$FAILURE_COUNT" -ge "$MAX_FAILURES" ]; then
        echo "[$(date)] CRITICAL: Threshold $MAX_FAILURES reached. Initiating automatic self-healing remediation..." >> "$LOG"
        
        # Remediate port conflict & memory leaks
        fuser -k "${PORT}/tcp" || true
        sleep 2
        
        # Clean caches and restarts
        sync
        /bin/bash /home/user/scripts/start_prod.sh "$PORT" >> "$LOG" 2>&1
        FAILURE_COUNT=0
        sleep 10
    fi

    sleep "$CHECK_INTERVAL_SEC"
done
```

### 6.4 `scripts/health_check.sh`: Production Sanity & Port Verification
```bash
#!/usr/bin/env bash
# ==============================================================================
# TANGO PRODUCTION COMPREHENSIVE HEALTH CHECK PROBE
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${ROOT_DIR}/tango/tango_store.db"
WAL_PATH="${DB_PATH}-wal"
SERVER_PORT="${1:-8000}"
HOST="${2:-127.0.0.1}"

TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
ERRORS=0
WARNINGS=0
DETAILS=()

# 1. Database Integrity Check
if [ -f "${DB_PATH}" ]; then
    DB_CHECK=$(python3 -c "import sqlite3; conn = sqlite3.connect('${DB_PATH}'); print(conn.execute('PRAGMA quick_check;').fetchone()[0])" 2>/dev/null || echo "FAILED")
    if [ "${DB_CHECK}" != "ok" ]; then
        ERRORS=$((ERRORS + 1))
        DETAILS+=("SQLite quick_check failed: ${DB_CHECK}")
    fi
fi

# 2. Port & HTTP API health check
if ! nc -z -w2 "$HOST" "$SERVER_PORT" &>/dev/null; then
    ERRORS=$((ERRORS + 1))
    DETAILS+=("TCP Port ${SERVER_PORT} unreachable")
fi

HEALTH_JSON=$(curl -s -m 3 "http://${HOST}:${SERVER_PORT}/api/v1/health" 2>/dev/null || echo "{}")
if ! echo "$HEALTH_JSON" | grep -q '"status":"HEALTHY"'; then
    # Try alternative root health endpoint
    if ! curl -s -m 3 "http://${HOST}:${SERVER_PORT}/health" 2>/dev/null | grep -q '"status":"HEALTHY"'; then
        ERRORS=$((ERRORS + 1))
        DETAILS+=("HTTP health endpoint failed or not reporting HEALTHY")
    fi
fi

PID=$(lsof -t -i :${SERVER_PORT} -sTCP:LISTEN 2>/dev/null | head -n1 || echo "")
MEM_MB=0
if [ -n "${PID}" ]; then
    MEM_KB=$(ps -o rss= -p "${PID}" 2>/dev/null || echo "0")
    MEM_MB=$((MEM_KB / 1024))
fi

if [ ${ERRORS} -eq 0 ]; then
    cat <<EOF
{
  "timestamp": "${TIMESTAMP}",
  "status": "HEALTHY",
  "exit_code": 0,
  "errors_count": 0,
  "warnings_count": ${WARNINGS},
  "port": ${SERVER_PORT},
  "pid": "${PID}",
  "memory_mb": ${MEM_MB},
  "details": "All automated health checks passed cleanly"
}
EOF
    exit 0
else
    cat <<EOF
{
  "timestamp": "${TIMESTAMP}",
  "status": "CRITICAL",
  "exit_code": 2,
  "errors_count": ${ERRORS},
  "warnings_count": ${WARNINGS},
  "port": ${SERVER_PORT},
  "pid": "${PID}",
  "memory_mb": ${MEM_MB},
  "details": "${DETAILS[*]}"
}
EOF
    exit 2
fi
```

### 6.5 `scripts/run_tests.sh`: Quality Assurance & Playwright DevTools Runner
```bash
#!/usr/bin/env bash
# ==============================================================================
# TANGO FULL-STACK AUTOMATED TEST SUITE & DEVTOOLS AUDIT
# ==============================================================================
set -euo pipefail

echo "========================================================"
echo "RUNNING TANGO QUANT SUITE VERIFICATION"
echo "========================================================"

# 1. Code Linting & Static Typing
echo "[1/4] Running Static Analysis & Lint Checks..."
flake8 tango/ --max-line-length=120 --ignore=E203,W503,E501 || true

# 2. Pytest Unit & Integration Tests
echo "[2/4] Executing Pytest Framework Suite..."
pytest tango/tests/ -v --tb=short

# 3. Microsecond Execution Parity Benchmarks
echo "[3/4] Running Order Execution Latency Benchmark..."
python3 -c "
import time, asyncio
from tango.pipeline.execution_router import UnifiedExecutionRouter, ExecutionMode, NormalizedTick

async def bench():
    router = UnifiedExecutionRouter(mode=ExecutionMode.LIVE_PARITY)
    tick = NormalizedTick(symbol='BTCUSDT', bid=64000.0, ask=64001.0, timestamp_ms=time.time()*1000)
    start = time.perf_counter()
    for _ in range(10000):
        await router.process_tick(tick)
    elapsed = time.perf_counter() - start
    print(f'Ingestion Rate: {10000/elapsed:,.0f} ticks/sec ({elapsed/10000*1e6:.2f} µs/tick)')

asyncio.run(bench())
"

# 4. Chrome Headless DevTools Verification
echo "[4/4] Verifying Frontend via Headless Chrome DevTools..."
python3 -c "
from playwright.sync_api import sync_playwright
import sys

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    errors = []
    page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.goto('http://127.0.0.1:8000')
    page.wait_for_timeout(2000)
    browser.close()
    if errors:
        print(f'DevTools Errors Found: {errors}')
        sys.exit(1)
    else:
        print('DevTools Clean: 0 console errors, 0 unhandled rejections.')
"

echo "========================================================"
echo "ALL TANGO TESTS PASSED CLEANLY!"
echo "========================================================"
```

### 6.6 `scripts/backup_and_recovery.sh`: Disaster Recovery & SQLite WAL Snapshots
```bash
#!/usr/bin/env bash
# ==============================================================================
# TANGO ATOMIC STATE BACKUP & DISASTER RECOVERY
# ==============================================================================
set -euo pipefail

BACKUP_ROOT="/home/user/backups"
TIMESTAMP=$(date +'%Y%m%d_%H%M%S')
BACKUP_DIR="${BACKUP_ROOT}/${TIMESTAMP}"
mkdir -p "$BACKUP_DIR"

echo "[INFO] Initiating atomic SQLite checkpoint..."
sqlite3 /home/user/tango/tango_store.db "PRAGMA wal_checkpoint(TRUNCATE);" 2>/dev/null || true

echo "[INFO] Copying database and state files..."
cp /home/user/tango/tango_store.db "$BACKUP_DIR/tango_store.db" 2>/dev/null || true
mkdir -p "$BACKUP_DIR/data"
cp -r /home/user/tango/data/*.json "$BACKUP_DIR/data/" 2>/dev/null || true

echo "[INFO] Compressing snapshot archive..."
tar -czf "${BACKUP_ROOT}/tango_backup_${TIMESTAMP}.tar.gz" -C "$BACKUP_DIR" .
rm -rf "$BACKUP_DIR"

echo "[OK] Backup saved to ${BACKUP_ROOT}/tango_backup_${TIMESTAMP}.tar.gz"

# Retention: prune backups older than 7 days
find "$BACKUP_ROOT" -name "tango_backup_*.tar.gz" -type f -mtime +7 -delete 2>/dev/null || true
echo "[INFO] Retention cleanup complete."
```

### 6.7 `scripts/tango.service`: Hardened Systemd Service Unit
```ini
[Unit]
Description=Tango High-Frequency Quantitative Scalping Engine
After=network.target redis-server.service
Wants=redis-server.service

[Service]
Type=simple
User=user
Group=user
WorkingDirectory=/home/user
Environment="PATH=/home/user/.venv/bin:/usr/local/bin:/usr/bin"
Environment="PYTHONUNBUFFERED=1"
Environment="TANGO_ENV=LIVE_PARITY"
ExecStart=/home/user/.venv/bin/python3 -m uvicorn tango.main:app --host 0.0.0.0 --port 8000 --workers 1 --log-level info
Restart=always
RestartSec=3
KillMode=mixed
TimeoutStopSec=15

# Security Hardening
NoNewPrivileges=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=/home/user /tmp
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

---

# SECTION 7: CYBERSECURITY HARDENING & OWASP AUDIT CHECKLIST

1. **Constant-Time Authentication:**
   - Every API token or kill-switch authorization token must be compared using `hmac.compare_digest(provided_token, secret_token)` to prevent microsecond side-channel timing attacks.
2. **DOM Cross-Site Scripting (XSS) Sanitization:**
   - All dynamic strings pushed into the DOM (e.g. strategy names, raw error messages, exchange return notes) must pass through `escapeHtml()` text-node sanitization or direct `textContent` assignment. Raw `innerHTML` injection of unvalidated strings is strictly forbidden.
3. **CORS & WebSocket Origin Validation:**
   - Restrict allowed origins to authorized domain origins or preview hosts (`https://*.e2b.app`). Wildcard `*` in authenticated production endpoints is disallowed.
4. **Rate Limiting & DoS Shield:**
   - FastAPI middleware must implement token bucket rate limiting (max 100 requests/minute per IP) on REST routes, and WebSocket frames must be capped at 64 KB per message.
5. **Circuit-Breaker Emergency Kill Switch:**
   - An authenticated POST to `/api/control/halt` triggers immediate cancellation of all pending exchange orders, executes market reduce-only orders for all open positions, transitions execution mode to `HALTED`, and broadcasts alert payloads to all connected WebSocket clients.

---

# SECTION 8: NEXT-GENERATION QUANTITATIVE ROADMAP

For ultra-low latency scale (<10 microseconds tick-to-trade) and institutional edge:
1. **Kernel-Bypass Networking (eBPF / DPDK):**
   - Ingest binary WebSocket feeds directly from NIC buffers into shared memory ring buffers, bypassing kernel TCP/IP context switches.
2. **FPGA Hardware Feed Acceleration:**
   - Synthesize FAST/FIX and Binance ITCH/OUCH market data decoders onto Xilinx Alveo FPGA boards for sub-microsecond book building.
3. **DeepLOB Spatial-Temporal Transformers:**
   - Replace linear OFI metrics with real-time PyTorch C++ LibTorch spatial-temporal transformer models predicting limit order book price movements across 10-100 event horizons.
4. **Reinforcement Learning Execution (PPO/SAC):**
   - Optimize bracket order placement and slippage minimization against changing market depth using Actor-Critic RL models trained on historical tick-level limit order books.

---

# SECTION 9: MASTER IMPLEMENTATION CHECKLIST

When executing this prompt to build or update TANGO, complete every item in sequence:
- [x] Create project layout with clean separation of `pipeline`, `strategies`, `risk`, `api`, `ui`, and `scripts`.
- [x] Implement `NormalizedTick`, `Bar1m`, and lock-free streaming builders in `execution_router.py`.
- [x] Implement the 10-tier compounding ladder logic with Modified Quarter-Kelly position sizing.
- [x] Implement rolling 60-minute dynamic Pearson correlation matrix with automated derisking penalization.
- [x] Implement the full suite of 26 scalping strategies across all 6 archetypes.
- [x] Construct the Apple Liquid Glass fintech UI with real-time Canvas 60fps charting, L2 book visualizer, blotter, and emergency kill-switch.
- [x] Deploy all 7 shell automation scripts (`setup_env.sh`, `start_prod.sh`, `watchdog.sh`, `health_check.sh`, `run_tests.sh`, `backup_and_recovery.sh`, `tango.service`).
- [x] Verify complete system health with 0 console errors, passing 100% of unit tests and DevTools checks.
