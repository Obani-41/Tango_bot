"""
Evaluator Consensus Voting Matrix (Adapted from OctoBot Matrix & Strategy Evaluators)
===================================================================================
Aggregates independent micro-evaluators into a unified, weighted consensus decision.

Each registered evaluator emits a normalized signal score s ∈ [-1.0, +1.0]:
- -1.0: Strong Bearish / Strong Short
-  0.0: Neutral
- +1.0: Strong Bullish / Strong Long

Computes the weighted consensus:
    Consensus = Σ(w_i * s_i) / Σ(w_i)

Enforces:
1. Quorum verification: A minimum ratio of active evaluators must report.
2. Threshold gating: Action signals are only emitted when consensus breaches
   configurable activation thresholds (e.g., ≥ +0.60 for LONG, ≤ -0.60 for SHORT).
"""

from dataclasses import dataclass
from typing import Dict, List, Optional
import time


@dataclass
class EvaluatorEntry:
    evaluator_id: str
    weight: float
    current_score: float = 0.0
    last_update_ts: float = 0.0


class EvaluatorConsensusMatrix:
    def __init__(
        self,
        long_threshold: float = 0.60,
        short_threshold: float = -0.60,
        score_ttl_sec: float = 30.0,
    ):
        self.long_threshold = long_threshold
        self.short_threshold = short_threshold
        self.score_ttl_sec = score_ttl_sec

        self._evaluators: Dict[str, EvaluatorEntry] = {}

    def register_evaluator(self, evaluator_id: str, weight: float = 1.0) -> None:
        """Registers a new evaluator with an assigned relative weight."""
        if weight <= 0.0:
            raise ValueError("Evaluator weight must be strictly positive")
        self._evaluators[evaluator_id] = EvaluatorEntry(
            evaluator_id=evaluator_id,
            weight=weight,
            current_score=0.0,
            last_update_ts=0.0,
        )

    def set_score(
        self,
        evaluator_id: str,
        score: float,
        timestamp: Optional[float] = None,
    ) -> None:
        """Updates the score of an evaluator. Clamped to [-1.0, +1.0]."""
        if evaluator_id not in self._evaluators:
            raise KeyError(f"Evaluator '{evaluator_id}' not registered")

        clamped_score = max(-1.0, min(1.0, float(score)))
        ts = timestamp if timestamp is not None else time.time()

        entry = self._evaluators[evaluator_id]
        entry.current_score = clamped_score
        entry.last_update_ts = ts

    def calculate_consensus(
        self,
        min_quorum_pct: float = 0.5,
        current_timestamp: Optional[float] = None,
    ) -> Dict:
        """
        Calculates the weighted consensus score across active evaluators.
        Returns:
            dict containing consensus score, direction, active count, and breakdown.
        """
        ts = current_timestamp if current_timestamp is not None else time.time()
        total_registered = len(self._evaluators)

        if total_registered == 0:
            return {
                "consensus_score": 0.0,
                "direction": "NEUTRAL",
                "quorum_met": False,
                "active_count": 0,
                "total_count": 0,
                "breakdown": {},
            }

        # Filter active non-expired evaluators
        active_evaluators: List[EvaluatorEntry] = []
        for entry in self._evaluators.values():
            if (ts - entry.last_update_ts) <= self.score_ttl_sec and entry.last_update_ts > 0.0:
                active_evaluators.append(entry)

        quorum_ratio = len(active_evaluators) / total_registered
        quorum_met = quorum_ratio >= min_quorum_pct

        if not quorum_met or not active_evaluators:
            return {
                "consensus_score": 0.0,
                "direction": "NEUTRAL",
                "quorum_met": False,
                "active_count": len(active_evaluators),
                "total_count": total_registered,
                "breakdown": {e.evaluator_id: e.current_score for e in active_evaluators},
            }

        total_weight = sum(e.weight for e in active_evaluators)
        weighted_sum = sum(e.weight * e.current_score for e in active_evaluators)
        consensus_score = round(weighted_sum / total_weight, 4)

        if consensus_score >= self.long_threshold:
            direction = "LONG"
        elif consensus_score <= self.short_threshold:
            direction = "SHORT"
        else:
            direction = "NEUTRAL"

        return {
            "consensus_score": consensus_score,
            "direction": direction,
            "quorum_met": True,
            "active_count": len(active_evaluators),
            "total_count": total_registered,
            "breakdown": {e.evaluator_id: e.current_score for e in active_evaluators},
        }

    def clear(self) -> None:
        """Resets all evaluator scores."""
        for entry in self._evaluators.values():
            entry.current_score = 0.0
            entry.last_update_ts = 0.0
