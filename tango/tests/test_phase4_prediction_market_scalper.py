"""
Unit Tests for Phase 4: Prediction Market Binary Outcome Arbitrage Scalper.
"""

from decimal import Decimal
from datetime import datetime, timezone
import pytest
from tango.core.models import Tick
from tango.core.enums import OrderSide, OrderType
from tango.strategies.prediction_market_scalper import PredictionMarketBinaryScalper


def now_utc():
    return datetime.now(timezone.utc)


class TestPredictionMarketBinaryScalper:
    @pytest.fixture
    def scalper(self):
        return PredictionMarketBinaryScalper(
            strategy_id="test_pred_scalper",
            max_clip_usd=25.0,
            min_arb_spread_bps=150.0,  # 1.5% edge (cost < 0.985)
        )

    def test_dutch_book_arbitrage_trigger(self, scalper):
        # 1. Ingest YES tick at Ask = 0.51
        tick_yes = Tick(
            symbol="ELECTION_YES",
            timestamp=now_utc(),
            bid=Decimal("0.50"),
            ask=Decimal("0.51"),
            last=Decimal("0.505"),
        )
        sig1 = scalper.on_tick(tick_yes)
        assert sig1 is None  # Only 1 leg known so far

        # 2. Ingest NO tick at Ask = 0.45 (Total cost = 0.51 + 0.45 = 0.96 < 0.985)
        tick_no = Tick(
            symbol="ELECTION_NO",
            timestamp=now_utc(),
            bid=Decimal("0.44"),
            ask=Decimal("0.45"),
            last=Decimal("0.445"),
        )
        sig2 = scalper.on_tick(tick_no)

        assert sig2 is not None
        assert sig2.side == OrderSide.BUY
        assert sig2.confidence == 0.98
        assert sig2.metadata["strategy"] == "DUTCH_BOOK_ARBITRAGE"
        assert sig2.metadata["combined_cost"] == 0.96
        assert sig2.metadata["net_edge_pct"] == 4.0  # 4% risk-free edge

    def test_no_arbitrage_when_efficient_market(self, scalper):
        tick_yes = Tick(
            symbol="FED_RATE_CUT_YES",
            timestamp=now_utc(),
            bid=Decimal("0.50"),
            ask=Decimal("0.51"),
            last=Decimal("0.505"),
        )
        scalper.on_tick(tick_yes)

        # Total cost = 0.51 + 0.50 = 1.01 > 0.985 -> No arbitrage
        tick_no = Tick(
            symbol="FED_RATE_CUT_NO",
            timestamp=now_utc(),
            bid=Decimal("0.49"),
            ask=Decimal("0.50"),
            last=Decimal("0.495"),
        )
        sig = scalper.on_tick(tick_no)
        assert sig is None

    def test_probability_extreme_overbought_fade(self, scalper):
        tick_surge = Tick(
            symbol="OUTCOME_A",
            timestamp=now_utc(),
            bid=Decimal("0.90"),
            ask=Decimal("0.92"),
            last=Decimal("0.91"),
        )
        sig = scalper.on_tick(tick_surge)

        assert sig is not None
        assert sig.side == OrderSide.SELL
        assert sig.metadata["strategy"] == "PROBABILITY_EXTREME_FADE"
        assert sig.metadata["type"] == "OVERBOUGHT"
        assert float(sig.take_profit) < 0.91

    def test_probability_extreme_oversold_bounce(self, scalper):
        tick_dump = Tick(
            symbol="OUTCOME_B",
            timestamp=now_utc(),
            bid=Decimal("0.08"),
            ask=Decimal("0.10"),
            last=Decimal("0.09"),
        )
        sig = scalper.on_tick(tick_dump)

        assert sig is not None
        assert sig.side == OrderSide.BUY
        assert sig.metadata["strategy"] == "PROBABILITY_EXTREME_FADE"
        assert sig.metadata["type"] == "OVERSOLD"
        assert float(sig.take_profit) > 0.09

    def test_market_resolution(self, scalper):
        settlement = scalper.resolve_market("ELECTION", "YES")
        assert settlement["status"] == "SETTLED"
        assert settlement["settlement_payout_usd"] == 1.00

        loss_settlement = scalper.resolve_market("ELECTION", "NO")
        assert loss_settlement["settlement_payout_usd"] == 0.00
