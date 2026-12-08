"""Unit tests for QuantLib C++ Mathematical & Derivative Upgrades."""

import math
import pytest
from tango.core.fast_core import (
    garman_klass_volatility_fast,
    double_barrier_hit_probability_fast,
    black_scholes_greeks_fast,
    garch11_update_fast,
    implied_volatility_solver_fast,
)


def test_garman_klass_volatility():
    # 5 bars of typical Bitcoin range action
    opens = [50000.0, 50200.0, 50100.0, 50400.0, 50300.0]
    highs = [50300.0, 50500.0, 50350.0, 50600.0, 50500.0]
    lows = [49800.0, 50000.0, 49950.0, 50200.0, 50100.0]
    closes = [50200.0, 50100.0, 50300.0, 50350.0, 50450.0]

    gk_vol = garman_klass_volatility_fast(opens, highs, lows, closes)
    assert gk_vol > 0.001
    assert gk_vol < 0.10

    # Empty inputs
    assert garman_klass_volatility_fast([], [], [], []) == 0.0


def test_double_barrier_hit_probability():
    spot = 50000.0
    take_profit = 51000.0  # +2% target
    stop_loss = 49500.0    # -1% stop

    # S is closer to stop loss than take profit, but with positive drift (+0.05)
    tp_prob, sl_prob = double_barrier_hit_probability_fast(
        spot=spot,
        take_profit=take_profit,
        stop_loss=stop_loss,
        drift=0.05,
        volatility=0.02,
    )
    assert 0.0 <= tp_prob <= 1.0
    assert 0.0 <= sl_prob <= 1.0
    assert pytest.approx(tp_prob + sl_prob, abs=1e-3) == 1.0

    # Boundary conditions
    tp_hit, sl_hit = double_barrier_hit_probability_fast(51500.0, 51000.0, 49500.0)
    assert tp_hit == 1.0
    assert sl_hit == 0.0

    tp_stop, sl_stop = double_barrier_hit_probability_fast(49000.0, 51000.0, 49500.0)
    assert tp_stop == 0.0
    assert sl_stop == 1.0


def test_black_scholes_greeks():
    spot = 50000.0
    strike = 50000.0  # ATM
    rate = 0.05
    dividend_yield = 0.0
    volatility = 0.50
    time_years = 0.25  # 3 months

    # Call Greeks
    call_greeks = black_scholes_greeks_fast(
        spot=spot,
        strike=strike,
        rate=rate,
        dividend_yield=dividend_yield,
        volatility=volatility,
        time_years=time_years,
        is_call=True,
    )

    assert call_greeks["price"] > 0.0
    # ATM call delta should be around 0.50 - 0.55 (with positive interest rate)
    assert 0.50 <= call_greeks["delta"] <= 0.60
    assert call_greeks["gamma"] > 0.0
    assert call_greeks["vega"] > 0.0
    assert call_greeks["theta"] < 0.0  # Time decay is negative

    # Put Greeks
    put_greeks = black_scholes_greeks_fast(
        spot=spot,
        strike=strike,
        rate=rate,
        dividend_yield=dividend_yield,
        volatility=volatility,
        time_years=time_years,
        is_call=False,
    )
    assert put_greeks["price"] > 0.0
    assert -0.50 <= put_greeks["delta"] <= -0.40
    # Put-Call Parity: Call - Put = Spot - Strike * exp(-r*T)
    disc = math.exp(-rate * time_years)
    parity_lhs = call_greeks["price"] - put_greeks["price"]
    parity_rhs = spot - strike * disc
    assert pytest.approx(parity_lhs, abs=2.0) == parity_rhs


def test_garch11_update():
    last_var = 0.0004  # 2% daily vol
    return_sq = 0.0016  # 4% shock return
    new_var = garch11_update_fast(last_variance=last_var, latest_return_sq=return_sq, omega=1e-6, alpha=0.09, beta=0.90)

    # Shocks should increase forecasted variance
    assert new_var > last_var


def test_implied_volatility_solver():
    spot = 50000.0
    strike = 50000.0
    rate = 0.05
    time_years = 0.25
    known_vol = 0.45

    # 1. Price option with known vol
    greeks = black_scholes_greeks_fast(spot, strike, rate, 0.0, known_vol, time_years, is_call=True)
    target_price = greeks["price"]

    # 2. Invert price back to vol via Newton-Raphson solver
    solved_iv = implied_volatility_solver_fast(
        target_price=target_price,
        spot=spot,
        strike=strike,
        rate=rate,
        time_years=time_years,
        is_call=True,
    )

    assert pytest.approx(solved_iv, abs=1e-3) == known_vol
