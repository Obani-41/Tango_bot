# Breadth Chart Methodology Reference

## Table of Contents
1. Core Philosophy & Framework
2. Chart 1: S&P 500 Breadth Index (200MA & 8MA)
3. Chart 2: All-Market Uptrend Stock Ratio
4. Two-Stage Visual Extraction Protocol
5. Combined Scenario Matrix (Step 6.2)
6. Strategy Positioning & Execution Rules

---

## 1. Core Philosophy & Framework

Market breadth measures the underlying participation and health of equities beneath major market indices. Surface index levels (e.g., S&P 500, Nasdaq 100) are cap-weighted and can conceal severe internal distribution or mask broad-based institutional accumulation.

This methodology combines two distinct timeframes:
- **Strategic Frame (Chart 1):** S&P 500 constituents above 200-day moving average smoothed with an 8-day moving average. Identifies secular macro regimes, cyclical tops, and capitulation bottoms.
- **Tactical Frame (Chart 2):** All-market percentage of equities in active technical uptrends. Identifies short-term swing entry/exit windows and regime transitions (Green vs Red).

---

## 2. Chart 1: S&P 500 Breadth Index (200MA & 8MA)

### Key Indicator Metrics
- **200-Day MA Breadth (Green Line):** Long-term secular benchmark.
  - $\ge 60.0\%$: Healthy expansion.
  - $50.0\% - 60.0\%$: Neutral / consolidation range.
  - $< 50.0\%$: Bearish distribution / structural impairment.
- **8-Day MA Breadth (Orange Line):** Intermediate momentum oscillator.
  - $\ge 73.0\%$: Overbought / cycle peak territory (Red ▲ Peak zone).
  - $60.0\% - 73.0\%$: Healthy bullish momentum.
  - $40.0\% - 60.0\%$: Neutral / pullback digestion zone.
  - $23.0\% - 40.0\%$: Oversold zone.
  - $< 23.0\%$: Extreme capitulation / cyclical bottom (Purple ▼ Trough zone).

### Historical Baseline Thresholds
- **Average Peaks (200MA):** `0.73` (73%) — Historical exhaustion level where major institutional distribution occurs.
- **Average Troughs (8MA < 0.40):** `0.23` (23%) — Historical panic washouts offering asymmetrical long opportunities.

### Signal Markers
- **Peaks (Tops) [Red ▲]:** 200MA reaches or rolls over from the 0.73 zone. Active signal: Trim long exposure, tighten trailing stops, hedge.
- **Troughs (Bottoms) [Blue ▼]:** Cyclical bottom on the 200MA breadth line.
- **Extreme Troughs [Purple ▼]:** 8MA plunges below 0.40 into the 0.23 baseline. Confirms multi-quarter capitulation.
- **Reversal Confirmation:**
  - *Confirmed Buy:* Trough formed + 2–3 consecutive periods of rising 8MA + currently rising above 55%.
  - *Failed Reversal:* Trough formed + initial bounce + rollover below prior low before reaching 55% $\implies$ STAY FLAT / WAIT.
  - *Moving Average Cross:* 8MA crossing above 200MA $\implies$ Golden Cross; 8MA crossing below 200MA $\implies$ Dead Cross.

---

## 3. Chart 2: All-Market Uptrend Stock Ratio

### Key Indicator Metrics
- **Uptrend Ratio (%):** Percentage of all actively traded US equities maintaining technical uptrends.
- **Overbought Ceiling:** `~37.2%` (Peach upper dashed line).
- **Oversold Floor:** `~9.2% - 9.5%` (Peach lower dashed line).
- **Extreme Panic Low:** `1.0% - 5.0%` (e.g., April 2025 washout).

### Color-Coded Regime States
- **GREEN (Active Uptrend):** Tactical buy phase. Swing breakouts (VCP, Momentum Burst, EP) have high follow-through rates.
- **RED (Active Downtrend):** Tactical sell / defensive phase. Swing breakouts fail frequently; cash priority or short exposure.
- **GRAY (Transition State):** Churning / inflection phase. Monitor for color commitment.

### Transition Rules
- **Red-to-Green Transition:** Initiates fresh tactical swing buy cycle. Anchor stops to the swing low of the preceding Red phase.
- **Green-to-Red Transition:** Mandates defensive action. Stop all new breakout purchases; scale down or exit existing swing holdings.

---

## 4. Two-Stage Visual Extraction Protocol (Step 1.5)

To prevent models and analysts from mistaking past historical cycle troughs (e.g., mid-2025 dip at ~30%) for current data points, analysis must follow the **Two-Stage Protocol**:

| Stage | Scope | Objective |
| :--- | :--- | :--- |
| **Stage 1: Full Chart** | Entire historical timeframe (2016–Present) | Frame cyclical context, past peak/trough symmetry, and multi-year trend. |
| **Stage 2: Right Edge** | Rightmost 20%–25% cropped window | Extract exact current values, slope direction, moving average spread, and color status. |

**Precedence Rule:** If Stage 1 visual impressions conflict with Stage 2 right-edge measurements, **Stage 2 (Right Edge) strictly takes precedence**.

---

## 5. Combined Scenario Matrix (Step 6.2)

| Scenario | Strategic (Chart 1) | Tactical (Chart 2) | Execution Directives |
| :--- | :--- | :--- | :--- |
| **Scenario 1: Both Bullish** | 8MA rising, 200MA not peaked | Green (uptrend), ratio rising from oversold | **Maximum Bullish:** Aggressive swing long positioning, full position sizing ($100\%$ risk budget). |
| **Scenario 2: Strategic Bullish, Tactical Bearish** | 8MA rising, 200MA not peaked | Red (downtrend), ratio falling / elevated | **Hold Core, Wait Tactical:** Maintain long-term core equity holdings; pause new swing breakout entries. |
| **Scenario 3: Strategic Bearish, Tactical Bullish** | 200MA peaked or declining | Green (uptrend), ratio rising | **Counter-Trend Rally:** Fast swing scalps only, quick profits, strict trailing stops, zero long-term holds. |
| **Scenario 4: Both Bearish** | Both MAs declining | Red (downtrend), ratio falling | **Defensive Capital Preservation:** 100% cash priority, no long purchases, systematic shorting or inverse ETF exposure. |

---

## 6. Strategy Positioning & Execution Rules

1. **Macro Regime Authority:**
   - When 200MA breadth is $\ge 60\%$, the market is in a structural expansion. Dips in the 8MA toward the 200MA represent buying opportunities rather than bear markets.
2. **Tactical Permission Gate:**
   - Never initiate aggressive new swing risk when Chart 2 is in an active **RED** phase, regardless of how attractive individual stock charts appear.
3. **Elevated Trough Bullish Divergence:**
   - When a tactical correction bottoms at an elevated trough (e.g., 19% instead of 9%), it indicates robust institutional accumulation beneath the surface.
