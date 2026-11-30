"""
Dynamic Rolling Correlation Engine.
Calculates 60-minute rolling Pearson return correlations across active instruments,
constructs an adjacency graph of pairs exceeding |r| >= 0.65 threshold,
and executes connected-components clustering to dynamically update risk buckets
directly inside CompoundingLadderRiskManager and MultiExchangeRiskManager.
"""

from __future__ import annotations
import time
import math
from collections import deque
from typing import Deque, Dict, List, Set, Tuple, Optional, Any
import numpy as np


class DynamicCorrelationEngine:
    """
    Rolling Pearson correlation calculator & connected-components graph clusterer.
    Regroups symbols into dynamic risk clusters (DYN_CLUSTER_X) or isolated buckets (ISO_SYMBOL)
    in real time to prevent hidden macro leverage while maximizing calm-market capacity.
    """

    def __init__(
        self,
        window_minutes: int = 60,
        correlation_threshold: float = 0.65,
        recalc_interval_sec: int = 60,
    ):
        self.window_minutes = window_minutes
        self.threshold = correlation_threshold
        self.recalc_interval_sec = recalc_interval_sec

        # Stores aligned 1-minute bar closes: {symbol: deque([p_0, p_1, ...])}
        self.price_history: Dict[str, Deque[float]] = {}
        self.last_recalc_ts: float = 0.0
        self.latest_matrix: Dict[Tuple[str, str], float] = {}
        self.current_buckets: Dict[str, str] = {}
        self.active_clusters: Dict[str, List[str]] = {}

    def _normalize_symbol(self, s: str) -> str:
        return s.replace("/", "").replace("_", "").upper()

    def on_1m_bar_close(self, symbol: str, close_price: float) -> None:
        """Call once per minute per symbol from WebSocket bar builder or market loop."""
        if close_price <= 0:
            return
        norm_sym = self._normalize_symbol(symbol)
        # Store under both original and normalized symbol for resilient lookup
        for key in {symbol, norm_sym}:
            if key not in self.price_history:
                self.price_history[key] = deque(maxlen=self.window_minutes + 1)
            self.price_history[key].append(float(close_price))

    def _compute_log_returns(self) -> Tuple[List[str], np.ndarray]:
        """Builds an aligned (N_symbols x T_returns) matrix of 1-minute log returns."""
        # Only use canonical unique normalized symbols to avoid duplicate self-correlation
        eligible_symbols = [
            sym for sym, prices in self.price_history.items()
            if "/" not in sym and len(prices) >= max(10, self.window_minutes // 4)
        ]
        if len(eligible_symbols) < 2:
            # Fallback to any symbols if normalized filtering is too restrictive
            eligible_symbols = [
                sym for sym, prices in self.price_history.items()
                if len(prices) >= max(10, self.window_minutes // 4)
            ]

        # De-duplicate normalized representations
        seen_norms = set()
        unique_symbols = []
        for s in eligible_symbols:
            ns = self._normalize_symbol(s)
            if ns not in seen_norms:
                seen_norms.add(ns)
                unique_symbols.append(s)

        if len(unique_symbols) < 2:
            return unique_symbols, np.array([])

        # Align to the shortest available history among eligible symbols
        min_len = min(len(self.price_history[s]) for s in unique_symbols)
        if min_len < 3:
            return unique_symbols, np.array([])

        returns_list = []
        valid_symbols = []

        for sym in unique_symbols:
            prices = np.array(list(self.price_history[sym])[-min_len:], dtype=np.float64)
            if np.any(prices <= 0):
                prices = np.maximum(prices, 1e-9)
            log_ret = np.diff(np.log(prices))
            # Skip flat/dead feeds with zero variance
            if np.std(log_ret) > 1e-9:
                returns_list.append(log_ret)
                valid_symbols.append(sym)

        if len(valid_symbols) < 2:
            return valid_symbols, np.array([])

        return valid_symbols, np.vstack(returns_list)

    def update_risk_manager_buckets(self, risk_manager, force: bool = False) -> Dict[str, str]:
        """
        Recalculates 1-hour return correlations and reassigns correlation_bucket
        directly inside CompoundingLadderRiskManager and MultiExchangeRiskManager.
        """
        now = time.time()
        if not force and (now - self.last_recalc_ts) < self.recalc_interval_sec and self.current_buckets:
            return self.current_buckets

        self.last_recalc_ts = now
        symbols, return_matrix = self._compute_log_returns()

        # Default fallback: each symbol sits in its own isolated bucket until correlated
        assignments: Dict[str, str] = {
            sym: f"ISO_{self._normalize_symbol(sym)}" for sym in risk_manager.specs.keys()
        }

        self.active_clusters.clear()

        if len(symbols) >= 2 and return_matrix.size > 0:
            corr_matrix = np.corrcoef(return_matrix)
            n = len(symbols)

            # Build adjacency graph where |correlation| >= threshold
            adj: Dict[str, Set[str]] = {s: set() for s in symbols}
            self.latest_matrix.clear()

            for i in range(n):
                for j in range(i + 1, n):
                    r = float(corr_matrix[i, j])
                    if np.isnan(r):
                        continue
                    sym_a = self._normalize_symbol(symbols[i])
                    sym_b = self._normalize_symbol(symbols[j])
                    self.latest_matrix[(sym_a, sym_b)] = round(r, 3)
                    self.latest_matrix[(sym_b, sym_a)] = round(r, 3)

                    # Check absolute correlation (catches both +0.80 and -0.80 inverse pairs like EURUSD/USDJPY)
                    if abs(r) >= self.threshold:
                        adj[symbols[i]].add(symbols[j])
                        adj[symbols[j]].add(symbols[i])

            # Connected-components clustering to group correlated symbols
            visited: Set[str] = set()
            cluster_id = 0

            for sym in symbols:
                if sym not in visited:
                    component: List[str] = []
                    stack = [sym]
                    visited.add(sym)
                    while stack:
                        curr = stack.pop()
                        component.append(curr)
                        for neighbor in adj[curr]:
                            if neighbor not in visited:
                                visited.add(neighbor)
                                stack.append(neighbor)

                    if len(component) > 1:
                        bucket_name = f"DYN_CLUSTER_{cluster_id}"
                        cluster_id += 1
                        members = [self._normalize_symbol(m) for m in component]
                        self.active_clusters[bucket_name] = members
                        for member in component:
                            norm_m = self._normalize_symbol(member)
                            assignments[member] = bucket_name
                            assignments[norm_m] = bucket_name

        # Push updated buckets live into Risk Manager specs and active positions
        for sym, new_bucket in assignments.items():
            norm_s = self._normalize_symbol(sym)
            if sym in risk_manager.specs:
                risk_manager.specs[sym].correlation_bucket = new_bucket
            if norm_s in risk_manager.specs:
                risk_manager.specs[norm_s].correlation_bucket = new_bucket

            for pos_key, pos in list(risk_manager.open_positions.items()):
                if pos.symbol in (sym, norm_s):
                    pos.correlation_bucket = new_bucket

        self.current_buckets = assignments
        return assignments

    def get_correlation_matrix_telemetry(self) -> Dict[str, Any]:
        """Provides serializable telemetry for UI radar & dev monitoring dashboards."""
        pairs = []
        for (a, b), r in self.latest_matrix.items():
            if a < b:  # unique pairs only
                pairs.append({
                    "symbol_a": a,
                    "symbol_b": b,
                    "correlation": r,
                    "is_clustered": abs(r) >= self.threshold,
                })
        pairs.sort(key=lambda x: abs(x["correlation"]), reverse=True)

        return {
            "window_minutes": self.window_minutes,
            "threshold": self.threshold,
            "recalc_interval_sec": self.recalc_interval_sec,
            "last_recalc_ts": self.last_recalc_ts,
            "active_clusters": self.active_clusters,
            "current_buckets": self.current_buckets,
            "top_pairs": pairs[:20],
            "total_tracked_symbols": len(self.price_history),
        }

    def preload_realistic_history(self, num_bars: int = 60) -> None:
        """
        Pre-seeds realistic correlated & uncorrelated price histories so the
        correlation engine is immediately functional from cold-boot.
        """
        import numpy as np
        t = np.linspace(0, 1, num_bars)

        # 1. Macro market factor (drives BTC, ETH, SOL, PEPE correlations during normal/crash regimes)
        macro_shock = np.sin(t * 3.14 * 2) * 0.02 + np.random.normal(0, 0.002, num_bars)

        # 1000PEPE & DOGE (High meme correlation ~0.78)
        p_pepe = 0.0125 * np.exp(np.cumsum(macro_shock * 1.5 + np.random.normal(0, 0.003, num_bars)))
        p_doge = 0.1500 * np.exp(np.cumsum(macro_shock * 1.4 + np.random.normal(0, 0.003, num_bars)))

        # SOL & BTC & ETH (Crypto Beta ~0.82)
        p_btc = 67000.0 * np.exp(np.cumsum(macro_shock * 1.0 + np.random.normal(0, 0.002, num_bars)))
        p_eth = 3500.0 * np.exp(np.cumsum(macro_shock * 1.1 + np.random.normal(0, 0.0025, num_bars)))
        p_sol = 160.0 * np.exp(np.cumsum(macro_shock * 1.3 + np.random.normal(0, 0.003, num_bars)))

        # Deriv Synthetics (Mathematically PRNG uncorrelated, r ~ 0.01)
        p_step = 1000.0 * np.exp(np.cumsum(np.random.normal(0, 0.0015, num_bars)))
        p_r75 = 550.0 * np.exp(np.cumsum(np.random.normal(0, 0.002, num_bars)))

        # Forex Majors (Inverse pairs: EURUSD vs USDJPY, r ~ -0.80)
        fx_shock = np.sin(t * 3.14 * 1.5) * 0.008 + np.random.normal(0, 0.001, num_bars)
        p_eur = 1.0850 * np.exp(np.cumsum(fx_shock))
        p_jpy = 152.00 * np.exp(np.cumsum(-fx_shock + np.random.normal(0, 0.0008, num_bars)))

        # Gold XAUUSD (tied inversely to USD)
        p_gold = 2735.0 * np.exp(np.cumsum(fx_shock * 1.2 + np.random.normal(0, 0.0015, num_bars)))

        # Micro Futures & Equities
        p_mnq = 20000.0 * np.exp(np.cumsum(macro_shock * 0.8 + np.random.normal(0, 0.002, num_bars)))
        p_nvda = 135.0 * np.exp(np.cumsum(macro_shock * 0.9 + np.random.normal(0, 0.0025, num_bars)))

        series_map = {
            "1000PEPEUSDT": p_pepe,
            "DOGEUSDT": p_doge,
            "BTCUSDT": p_btc,
            "ETHUSDT": p_eth,
            "SOLUSDT": p_sol,
            "STEP_INDEX": p_step,
            "R_75": p_r75,
            "EURUSD": p_eur,
            "USDJPY": p_jpy,
            "XAUUSD": p_gold,
            "MNQ": p_mnq,
            "NVDA": p_nvda,
        }

        for sym, series in series_map.items():
            for p in series:
                self.on_1m_bar_close(sym, float(p))
