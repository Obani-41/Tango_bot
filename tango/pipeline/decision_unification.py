"""
Decision Unification & Conflict Arbitration Engine for Tango Market Ingest Pipeline.
Solves inconsistencies and conflicting signals across:
1. Multi-Stream News & Sentiment (Finnhub vs. GDELT 2.0 vs. ForexFactory Red Folders).
2. Strategy Directional Conflicts (Opposing scalpers on the same symbol causing churn/spread waste).
3. Order Flow vs. Sentiment Divergence (Headline hype vs. toxic L2 order book absorption/distribution).
4. $30 Micro-Capital Feasibility & Correlation Bucket Alignment.
"""

from __future__ import annotations
import logging
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Any, Tuple

from tango.core.enums import OrderSide, StrategyArchetype
from tango.core.models import Signal, OrderBook, utc_now
from tango.pipeline.news_sentiment_router import NewsSentimentRouter, RedFolderAction, MacroSentimentScore

logger = logging.getLogger("tango.pipeline.unification")


@dataclass(slots=True)
class UnifiedDecision:
    symbol: str
    approved: bool
    side: Optional[OrderSide]
    unified_confidence: float
    dominant_strategy_id: Optional[str]
    net_conviction_score: float  # -1.0 (strong short) to +1.0 (strong long)
    rejection_reason: Optional[str] = None
    news_sentiment_status: str = "ALIGNED"
    flow_sentiment_divergence: bool = False
    contributing_signals_count: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


class DecisionUnificationEngine:
    """
    Quantitative Decision Arbitrator and Inconsistency Resolver.
    Unifies disparate strategies, order book microstructure, and multi-stream news.
    """

    CONSENSUS_WINDOW_SECONDS: float = 2.0  # Window to aggregate concurrent strategy signals
    MIN_CONVICTION_THRESHOLD: float = 0.35  # Threshold below which opposing signals cancel out
    TOXIC_FLOW_DIVERGENCE_BPS: float = 2.5  # Bps divergence between news and order book micro-price

    def __init__(self, news_router: Optional[NewsSentimentRouter] = None):
        self.news_router = news_router
        self._pending_signals: Dict[str, List[Signal]] = {}
        self._last_signal_time: Dict[str, float] = {}
        self._arbitration_history: List[UnifiedDecision] = []

    def set_news_router(self, news_router: NewsSentimentRouter) -> None:
        self.news_router = news_router

    # ----------------------------------------------------------------------
    # 1. CORE UNIFICATION PIPELINE
    # ----------------------------------------------------------------------
    def unify_signals(
        self,
        signals: List[Signal],
        book: Optional[OrderBook] = None,
        strategy_confidences: Optional[Dict[str, float]] = None,
    ) -> List[UnifiedDecision]:
        """
        Unifies a batch of strategy signals into clear, non-conflicting trading decisions.
        Groups by symbol, checks news hierarchy, resolves directional conflicts, and audits against L2 flow.
        """
        if not signals:
            return []

        # Group signals by symbol
        by_symbol: Dict[str, List[Signal]] = {}
        for sig in signals:
            by_symbol.setdefault(sig.symbol, []).append(sig)

        unified_decisions: List[UnifiedDecision] = []
        for symbol, sig_list in by_symbol.items():
            decision = self._arbitrate_symbol_signals(
                symbol=symbol,
                signals=sig_list,
                book=book if (book and book.symbol == symbol) else None,
                strategy_confidences=strategy_confidences or {},
            )
            unified_decisions.append(decision)
            self._arbitration_history.append(decision)
            if len(self._arbitration_history) > 100:
                self._arbitration_history.pop(0)

        return unified_decisions

    def _arbitrate_symbol_signals(
        self,
        symbol: str,
        signals: List[Signal],
        book: Optional[OrderBook],
        strategy_confidences: Dict[str, float],
    ) -> UnifiedDecision:
        """
        Arbitrates conflicting signals for a single instrument:
        Step 1: Check ForexFactory Red-Folder Hard Veto (Zero-API local cache).
        Step 2: Check Finnhub vs. GDELT Sentiment Conflict.
        Step 3: Resolve Directional Cross-Strategy Conflict (Net Vector Math).
        Step 4: Audit Order Book Microstructure vs. Sentiment Divergence (Bull/Bear Trap Guard).
        """
        now = time.time()

        # ------------------------------------------------------------------
        # Step 1: ForexFactory Red-Folder Hard Calendar Override
        # ------------------------------------------------------------------
        if self.news_router:
            rf_action = self.news_router.get_red_folder_action(symbol)
            if rf_action.is_halted:
                return UnifiedDecision(
                    symbol=symbol,
                    approved=False,
                    side=None,
                    unified_confidence=0.0,
                    dominant_strategy_id=None,
                    net_conviction_score=0.0,
                    rejection_reason=f"RED_FOLDER_VETO: '{rf_action.event_name}' in progress ({rf_action.minutes_to_event}m). Hard pause.",
                    news_sentiment_status="RED_FOLDER_HALT",
                    contributing_signals_count=len(signals),
                )

        # ------------------------------------------------------------------
        # Step 2: Multi-Stream News Sentiment Conflict Analysis
        # ------------------------------------------------------------------
        sentiment_score = 0.0
        sentiment_dampener = 1.0
        sentiment_status = "ALIGNED"

        if self.news_router:
            macro = self.news_router.get_aggregate_sentiment()
            finnhub = macro.finnhub_score
            gdelt_norm = macro.gdelt_tone / 10.0  # normalize -1.0 to +1.0
            sentiment_score = macro.aggregate_score

            # Check if Finnhub (micro buzz) and GDELT 2.0 (macro geopolitical tone) directly conflict
            if (finnhub > 0.25 and gdelt_norm < -0.25) or (finnhub < -0.25 and gdelt_norm > 0.25):
                sentiment_status = "NEWS_CONFLICT"
                # Dampen confidence by 40% when sentiment feeds disagree
                sentiment_dampener = 0.60
                logger.info(f"[DECISION UNIFIER] Conflicting news sentiment for {symbol}: Finnhub={finnhub}, GDELT={gdelt_norm}. Dampener=0.60 applied.")

            # Check Central Bank Emergency Alert
            if getattr(macro, "has_central_bank_alert", False):
                sentiment_status = "CENTRAL_BANK_RISK_OFF"
                sentiment_dampener = min(sentiment_dampener, 0.40)
                logger.warning(f"[DECISION UNIFIER] Central Bank Alert active! Confidence dampened to {sentiment_dampener} for {symbol}.")

            # Check Crypto Panic Index
            is_crypto = any(c in symbol.upper() for c in ["BTC", "ETH", "SOL", "USDT"])
            if is_crypto and getattr(macro, "crypto_panic_index", 0.0) > 0.65:
                sentiment_status = "CRYPTO_PANIC"
                sentiment_dampener = min(sentiment_dampener, 0.50)
                logger.warning(f"[DECISION UNIFIER] Crypto Panic Index high ({macro.crypto_panic_index})! Confidence dampened for {symbol}.")

        # ------------------------------------------------------------------
        # Step 3: Strategy Directional Consensus & Conflict Arbitration
        # ------------------------------------------------------------------
        # Calculate weighted directional conviction:
        # Long signals contribute + (confidence * strat_weight), Short signals contribute - (confidence * strat_weight)
        long_score = 0.0
        short_score = 0.0
        dominant_long_strat = None
        dominant_short_strat = None
        max_long_conf = 0.0
        max_short_conf = 0.0

        for sig in signals:
            strat_rating = strategy_confidences.get(sig.strategy_id, 0.5)
            # Base weight combines signal confidence and strategy track record
            weight = sig.confidence * (0.5 + strat_rating * 0.5)

            if sig.side in (OrderSide.LONG, OrderSide.BUY):
                long_score += weight
                if sig.confidence > max_long_conf:
                    max_long_conf = sig.confidence
                    dominant_long_strat = sig.strategy_id
            elif sig.side in (OrderSide.SHORT, OrderSide.SELL):
                short_score += weight
                if sig.confidence > max_short_conf:
                    max_short_conf = sig.confidence
                    dominant_short_strat = sig.strategy_id

        total_weight = long_score + short_score
        if total_weight <= 0:
            return UnifiedDecision(
                symbol=symbol,
                approved=False,
                side=None,
                unified_confidence=0.0,
                dominant_strategy_id=None,
                net_conviction_score=0.0,
                rejection_reason="ZERO_WEIGHT_SIGNALS",
            )

        net_conviction = (long_score - short_score) / total_weight  # -1.0 to +1.0

        # Check for Strategy Directional Deadlock (Opposing scalpers cancelling each other)
        if long_score > 0 and short_score > 0:
            if abs(net_conviction) < self.MIN_CONVICTION_THRESHOLD:
                reason = (
                    f"STRATEGY_CONFLICT_DEADLOCK: Opposing signals detected ({dominant_long_strat} Long vs. "
                    f"{dominant_short_strat} Short). Net conviction {net_conviction:.2f} < {self.MIN_CONVICTION_THRESHOLD}. Trade vetoed to avoid spread churn."
                )
                logger.info(f"[DECISION UNIFIER] {reason}")
                return UnifiedDecision(
                    symbol=symbol,
                    approved=False,
                    side=None,
                    unified_confidence=0.0,
                    dominant_strategy_id=None,
                    net_conviction_score=round(net_conviction, 3),
                    rejection_reason=reason,
                    news_sentiment_status=sentiment_status,
                    contributing_signals_count=len(signals),
                )

        # Winning direction established
        is_long = net_conviction > 0
        winning_side = OrderSide.LONG if is_long else OrderSide.SHORT
        dominant_strat = dominant_long_strat if is_long else dominant_short_strat
        raw_confidence = max_long_conf if is_long else max_short_conf

        # ------------------------------------------------------------------
        # Step 4: Order Book Microstructure vs. Sentiment Divergence Guard
        # ------------------------------------------------------------------
        flow_divergence = False
        if book and book.best_bid and book.best_ask:
            micro_p = book.micro_price()
            mid_p = book.mid_price
            obi = book.order_book_imbalance(depth=5)

            if micro_p and mid_p:
                drift_bps = float((micro_p - mid_p) / mid_p * Decimal("10000"))

                # Bull Trap: Long signal requested, but order book micro-drift is sharply negative
                if is_long and (obi < Decimal("-0.30") or drift_bps < -self.TOXIC_FLOW_DIVERGENCE_BPS):
                    flow_divergence = True
                    return UnifiedDecision(
                        symbol=symbol,
                        approved=False,
                        side=winning_side,
                        unified_confidence=0.0,
                        dominant_strategy_id=dominant_strat,
                        net_conviction_score=round(net_conviction, 3),
                        rejection_reason=f"FLOW_DIVERGENCE_VETO: Bull Trap detected. OBI={obi:.2f}, Micro-Drift={drift_bps:.1f} bps against Long signal.",
                        news_sentiment_status=sentiment_status,
                        flow_sentiment_divergence=True,
                        contributing_signals_count=len(signals),
                    )

                # Bear Trap: Short signal requested, but order book micro-drift is sharply positive
                elif not is_long and (obi > Decimal("0.30") or drift_bps > self.TOXIC_FLOW_DIVERGENCE_BPS):
                    flow_divergence = True
                    return UnifiedDecision(
                        symbol=symbol,
                        approved=False,
                        side=winning_side,
                        unified_confidence=0.0,
                        dominant_strategy_id=dominant_strat,
                        net_conviction_score=round(net_conviction, 3),
                        rejection_reason=f"FLOW_DIVERGENCE_VETO: Bear Trap detected. OBI={obi:.2f}, Micro-Drift={drift_bps:.1f} bps against Short signal.",
                        news_sentiment_status=sentiment_status,
                        flow_sentiment_divergence=True,
                        contributing_signals_count=len(signals),
                    )

        # ------------------------------------------------------------------
        # Step 5: Final Confidence Synthesis
        # ------------------------------------------------------------------
        final_confidence = raw_confidence * sentiment_dampener
        # Modulate by absolute conviction strength
        final_confidence = min(0.98, max(0.10, final_confidence * (0.6 + abs(net_conviction) * 0.4)))

        return UnifiedDecision(
            symbol=symbol,
            approved=True,
            side=winning_side,
            unified_confidence=round(final_confidence, 3),
            dominant_strategy_id=dominant_strat,
            net_conviction_score=round(net_conviction, 3),
            news_sentiment_status=sentiment_status,
            flow_sentiment_divergence=False,
            contributing_signals_count=len(signals),
            metadata={
                "long_score": round(long_score, 3),
                "short_score": round(short_score, 3),
                "sentiment_dampener": sentiment_dampener,
                "sentiment_score": round(sentiment_score, 3),
            },
        )

    def get_recent_arbitrations(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Returns recent unified decision arbitration logs for UI / dev console."""
        return [
            {
                "symbol": d.symbol,
                "approved": d.approved,
                "side": d.side.value if d.side else None,
                "confidence": d.unified_confidence,
                "dominant_strategy": d.dominant_strategy_id,
                "net_conviction": d.net_conviction_score,
                "rejection_reason": d.rejection_reason,
                "news_status": d.news_sentiment_status,
                "signals_merged": d.contributing_signals_count,
                "timestamp": d.timestamp,
            }
            for d in reversed(self._arbitration_history[-limit:])
        ]
