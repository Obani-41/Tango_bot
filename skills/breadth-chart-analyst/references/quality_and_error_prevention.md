# Quality Standards and Error Prevention

Guidelines for report quality, objectivity, completeness, clarity, strategy adherence, and common analysis errors prevention.

---

## Quality Standards

Every market breadth analysis report must satisfy four core quality standards:

### 1. Objectivity
- **Evidence-First Analysis**: Every claim must be grounded in verified quantitative metrics, specific threshold crossings, and right-edge slope measurements.
- **Data Source Authority**: CSV data from `fetch_breadth_csv.py` serves as the authoritative primary source. Visual chart analysis serves as supplementary confirmation.
- **No Discretionary Narrative Bias**: Never inject personal market bias or external macroeconomic speculation that contradicts indicator readings. When signals conflict, document the divergence objectively.

### 2. Completeness
- **Dual-Timeframe Integration**: Always analyze both the strategic perspective (Chart 1: 200MA Breadth) and the tactical perspective (Chart 2: Uptrend Stock Ratio) whenever both are available.
- **Exhaustive Component Review**: Reports must document current levels, moving average spreads, dead/golden cross status, slope curvature, and sector breadth dispersion.
- **Probabilistic Scenarios**: Include 2–3 discrete forward-looking scenarios with explicit probabilities that sum to exactly 100%, each with trigger levels and invalidation criteria.

### 3. Clarity
- **Precise Numerical Metrics**: Always state exact percentages and differentials (e.g., "8MA is at 61.9%, 200MA is at 60.6%, spread is +1.30pt") rather than ambiguous qualifiers (e.g., "breadth is fairly high").
- **Clear Regime Identification**: Classify market conditions using standardized terminology (`healthy`, `neutral_bullish`, `overbought`, `caution`, `fragile`, `bearish`, `oversold`).
- **Tailored Action Directives**: Provide unambiguous, actionable recommendations segmented by investor profile:
  - Long-Term / Core Investors
  - Swing Traders
  - Active Tactical Traders / Day Traders

### 4. Strategy Adherence
- **Strict Signal Confirmation**: Enforce strict multi-period confirmation gates. Never declare an active BUY signal based solely on the appearance of a trough marker without confirming sustained upward momentum.
- **Precedence Hierarchy**: Respect the established hierarchy where long-term regime health (Chart 1) sets overall exposure caps, while tactical momentum (Chart 2) governs entry/exit timing.
- **Capital Preservation Priority**: When risk indicators trigger (e.g., Dead Cross, Green-to-Red transition, 200MA peak near 73%), immediately recommend defensive positioning, stop tightening, or hedging.

---

## Common Analysis Errors and How to Avoid Them

Historical review has identified five recurring failure modes when analyzing breadth charts. Review this section prior to finalizing any analysis report.

### Error 1: Confusing Line Colors (8MA Orange vs 200MA Green)
- **Symptoms**:
  - Mistaking the faster, volatile line for the 200-day moving average.
  - Claiming the 200MA is fluctuating rapidly or that the 8MA is a flat baseline.
- **Root Cause**: Failure to verify chart color legends before visual inspection.
- **Prevention**:
  - Execute Step 4.1.5 color verification protocol:
    - **8-Day MA = ORANGE line** (fast-moving, more volatile oscillator).
    - **200-Day MA = GREEN line** (slow-moving, secular trend benchmark).
  - Confirm visually that the orange line oscillates around the smoother green line.

### Error 2: Mistaking Historical Dips for Current Data Points (Violating Two-Stage Protocol)
- **Symptoms**:
  - Reporting the current 8MA at 25%–30% because a major mid-year trough is visually prominent on the full chart, while current right-edge breadth is actually 60%–65%.
- **Root Cause**: Anchoring on prominent historical chart features rather than isolating the right edge.
- **Prevention**:
  - Enforce Step 1.5 Two-Stage Analysis:
    1. Inspect full chart only for macro cyclical context.
    2. Run `extract_chart_right_edge.py <image_path> --percent 25` to crop the rightmost quarter.
    3. Measure current values exclusively from the right edge image. Stage 2 strictly takes precedence over Stage 1 impressions.

### Error 3: Declaring an Active BUY Signal on a Failed Reversal
- **Symptoms**:
  - Identifying a purple trough marker (▼) and prematurely declaring a "Confirmed Buy Signal" even though the 8MA has rolled over and is actively falling.
- **Root Cause**: Assuming every trough marker automatically guarantees a sustained upward reversal.
- **Prevention**:
  - Verify all 5 BUY confirmation gates:
    1. Trough marker present.
    2. Reversal initiated.
    3. At least 2–3 consecutive periods of rising 8MA.
    4. Rightmost trajectory is currently upward (positive slope, no downward hook).
    5. No rollover below recent swing low.
  - If 8MA turned down after 1–2 periods or failed below 60%, classify as **FAILED REVERSAL** → status remains **WAIT / FLAT**.

### Error 4: Ignoring Dead Cross or Downtrend Shading
- **Symptoms**:
  - Issuing an aggressive bullish recommendation while the 8MA is below the 200MA, or while pink background shading denotes an active downtrend regime.
- **Root Cause**: Focusing only on short-term bounces while ignoring structural moving average crossovers.
- **Prevention**:
  - Calculate the cross spread: $\Delta = \text{8MA} - \text{200MA}$.
  - If $\Delta < 0$, a **Dead Cross** is active. Maintain defensive exposure caps regardless of short-term bounces.
  - Check for pink background shading indicating systematic downtrend regimes.

### Error 5: Over-Relying on Fragile OpenCV Image Detection Instead of Primary CSV Fetch (Issue #7)
- **Symptoms**:
  - Parsing errors, missing reference lines, or inaccurate values caused by chart DPI, compression artifacts, or slight coordinate shifts.
- **Root Cause**: Treating computer vision as the primary source when structured tabular data is available.
- **Prevention**:
  - Follow the Data Source Priority Table:
    1. **Primary (Mandatory)**: `fetch_breadth_csv.py` for exact numerical figures, dead cross status, and sector data.
    2. **Supplementary**: Visual chart inspection and right-edge crops for trend shape, pattern confirmation, and qualitative context.
    3. OpenCV detection scripts (`detect_breadth_values.py`, `detect_uptrend_ratio.py`) are secondary diagnostic utilities, never the sole source of truth.
