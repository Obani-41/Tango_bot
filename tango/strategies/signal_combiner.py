"""
Weighted Voting Signal Combiner.
Merges signals across concurrent strategies using Beta-Bernoulli confidence posteriors
and dynamic regime multipliers.
"""

from __future__ import annotations
from decimal import Decimal
from typing import Dict, List, Optional

from tango.core.enums import OrderSide, OrderType, StrategyArchetype, RegimeType
from tango.core.models import Signal
from tango.strategies.regime_detector import QuantitativeRegimeDetector


class WeightedSignalCombiner:
    def __init__(self, regime_detector: QuantitativeRegimeDetector, consensus_threshold: float = 0.55):
        self.regime_detector = regime_detector
        self.consensus_threshold = consensus_threshold

    def combine(
        self,
        signals: List[Signal],
        confidence_map: Dict[str, float],   # strategy_id -> win_rate posterior
        archetype_map: Dict[str, StrategyArchetype],
    ) -> Optional[Signal]:
        if not signals:
            return None
        if len(signals) == 1:
            return signals[0]

        symbol = signals[0].symbol
        current_regime = self.regime_detector.get_regime(symbol)

        total_weight = 0.0
        weighted_score = 0.0
        candidate_qty = Decimal("0")

        for sig in signals:
            sid = sig.strategy_id
            archetype = archetype_map.get(sid, StrategyArchetype.SCALPING)
            regime_weight = self.regime_detector.get_archetype_weight(archetype, current_regime)
            conf_weight = confidence_map.get(sid, 0.5)

            effective_weight = regime_weight * conf_weight
            total_weight += effective_weight

            direction = 1.0 if sig.side == OrderSide.LONG else -1.0
            weighted_score += direction * effective_weight
            candidate_qty = max(candidate_qty, sig.desired_quantity)

        if total_weight <= 0.0:
            return None

        normalized_conviction = weighted_score / total_weight

        if abs(normalized_conviction) < self.consensus_threshold:
            return None  # Disagreement or weak conviction

        final_side = OrderSide.LONG if normalized_conviction > 0 else OrderSide.SHORT
        final_conf = min(0.99, max(0.50, abs(normalized_conviction)))

        # Pick primary signal metadata
        primary_sig = signals[0]

        return Signal(
            strategy_id="COMBINED_CONSENSUS",
            symbol=symbol,
            side=final_side,
            desired_quantity=candidate_qty,
            confidence=round(final_conf, 3),
            exchange=primary_sig.exchange,
            order_type=OrderType.MARKET,
            limit_price=primary_sig.limit_price,
            stop_loss=primary_sig.stop_loss,
            take_profit=primary_sig.take_profit,
            metadata={"consensus_score": round(normalized_conviction, 3), "regime": current_regime.value},
        )
