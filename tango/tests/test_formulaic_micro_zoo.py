"""Unit tests for FormulaicMicroZoo (Upgrade Package 2)."""

import pytest
from tango.strategies.formulaic_micro_zoo import FormulaicMicroZoo, MicroTick


def test_zoo_initialization():
    zoo = FormulaicMicroZoo(buffer_size=20)
    assert len(zoo.ticks) == 0
    alphas = zoo.compute_all_alphas()
    assert alphas["alpha_006"] == 0.0
    assert alphas["alpha_012"] == 0.0
    assert zoo.get_composite_score() == 0.0


def test_zoo_streaming_ticks():
    zoo = FormulaicMicroZoo(buffer_size=30)
    base_price = 50000.0

    # Stream 25 ascending bullish ticks with strong bid depth
    for i in range(25):
        zoo.push_tick(
            timestamp_ns=1_000_000_000 * i,
            bid_price=base_price + (i * 2.0),
            ask_price=base_price + (i * 2.0) + 0.5,
            bid_qty=15.0 + i,  # strong bid support
            ask_qty=3.0,
            last_price=base_price + (i * 2.0) + 0.25,
            last_qty=5.0,
            side=+1,
        )

    assert len(zoo.ticks) == 25
    alphas = zoo.compute_all_alphas()

    # All alphas should be computed without NaN or math domain errors
    for k, v in alphas.items():
        assert not isinstance(v, complex)
        assert -1.0 <= v <= 1.0 or (k == "amihud_illiq" and 0.0 <= v <= 1.0)

    # Bullish trend with heavy bid depth should produce positive gtja_019 and composite score
    assert alphas["gtja_019"] > 0.0
    composite = zoo.get_composite_score()
    assert -1.0 <= composite <= 1.0


def test_zoo_buffer_eviction():
    # Verify strict O(1) buffer size enforcement
    zoo = FormulaicMicroZoo(buffer_size=10)
    for i in range(50):
        zoo.push_tick(
            timestamp_ns=i,
            bid_price=100.0,
            ask_price=100.1,
            bid_qty=1.0,
            ask_qty=1.0,
            last_price=100.05,
            last_qty=1.0,
        )
    assert len(zoo.ticks) == 10
