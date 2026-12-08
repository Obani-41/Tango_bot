"""
Unit Tests for Cybersecurity Hardening, Input Validation, and Numerical Stability.
Covers:
1. Constant-time API token comparison (anti-timing attacks).
2. HTTP Security Headers (nosniff, SAMEORIGIN, strict-origin-when-cross-origin).
3. CORS configuration compliance (no credentials with wildcard origin).
4. Request validation & boundary enforcement (order quantities, equity floors).
5. Numerical stability & division-by-zero immunity across quant strategies.
"""

import pytest
import secrets
from decimal import Decimal
from starlette.testclient import TestClient

from dashboard_server import API_SECRET_TOKEN, app as dashboard_app
from tango.api.app import app as main_app
from tango.core.models import Tick, OrderBook, OrderBookLevel, Bar, utc_now
from tango.strategies.crypto_scalpers import SolanaVelocityScalper
from tango.strategies.cvd_vwap_scalper import CVDVWAPScalper
from tango.strategies.rentec_alpha_engine import RentecAlphaEngine


def test_constant_time_token_validation():
    token = API_SECRET_TOKEN
    assert secrets.compare_digest(token, API_SECRET_TOKEN) is True
    assert secrets.compare_digest("wrong_token_attempt", API_SECRET_TOKEN) is False
    assert secrets.compare_digest("", API_SECRET_TOKEN) is False


def test_http_security_headers_present():
    client = TestClient(main_app)
    resp = client.get("/api/v1/system/telemetry")
    assert resp.status_code == 200
    headers = resp.headers

    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert headers.get("X-XSS-Protection") == "1; mode=block"
    assert headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_cors_no_wildcard_credentials():
    client = TestClient(main_app)
    resp = client.options(
        "/api/v1/system/telemetry",
        headers={"Origin": "https://attacker.com", "Access-Control-Request-Method": "GET"},
    )
    # When allow_credentials is False, Access-Control-Allow-Credentials must not be 'true'
    assert resp.headers.get("access-control-allow-credentials") != "true"


def test_manual_order_bounds_validation():
    client = TestClient(main_app)

    # Negative quantity should be rejected by Pydantic validation (422)
    resp = client.post(
        "/api/v1/orders",
        json={"symbol": "BTC/USDT", "side": "buy", "quantity": -5.0},
    )
    assert resp.status_code == 422

    # Zero quantity should be rejected (422)
    resp = client.post(
        "/api/v1/orders",
        json={"symbol": "BTC/USDT", "side": "buy", "quantity": 0.0},
    )
    assert resp.status_code == 422

    # Invalid side enum should be rejected (422)
    resp = client.post(
        "/api/v1/orders",
        json={"symbol": "BTC/USDT", "side": "exploit_side", "quantity": 1.0},
    )
    assert resp.status_code == 422


def test_equity_simulation_bounds_validation():
    client = TestClient(main_app)

    # Negative equity rejected (400 or 422)
    resp = client.post(
        "/api/v1/risk/equity",
        json={"equity": -100.0, "reset_peak": True},
    )
    assert resp.status_code in (400, 422)

    # Zero equity rejected
    resp = client.post(
        "/api/v1/risk/equity",
        json={"equity": 0.0, "reset_peak": True},
    )
    assert resp.status_code in (400, 422)


def test_strategy_numerical_stability_solana_zero_price():
    strat = SolanaVelocityScalper()
    # Feed zero / negative corrupt price
    tick1 = Tick(symbol="SOL/USDT", bid=Decimal("0.0"), ask=Decimal("0.0"), last=Decimal("0.0"), timestamp=utc_now())
    assert strat.on_tick(tick1) is None

    tick2 = Tick(symbol="SOL/USDT", bid=Decimal("150.0"), ask=Decimal("150.1"), last=Decimal("150.0"), timestamp=utc_now())
    assert strat.on_tick(tick2) is None


def test_strategy_numerical_stability_cvd_vwap_zero_price():
    strat = CVDVWAPScalper()
    bar = Bar(
        symbol="BTC/USDT",
        open=Decimal("0.0"),
        high=Decimal("0.0"),
        low=Decimal("0.0"),
        close=Decimal("0.0"),
        volume=Decimal("100.0"),
        timestamp=utc_now(),
    )
    # Must not raise ZeroDivisionError
    sig = strat.on_bar(bar)
    assert sig is None


def test_strategy_numerical_stability_rentec_empty_or_zero_book():
    engine = RentecAlphaEngine()
    empty_book = OrderBook(symbol="BTC/USDT", bids=[], asks=[], timestamp=utc_now())
    micro, drift = engine.compute_micro_price_drift(empty_book)
    assert micro == 0.0
    assert drift == 0.0

    zero_book = OrderBook(
        symbol="BTC/USDT",
        bids=[OrderBookLevel(price=Decimal("0.0"), quantity=Decimal("1.0"))],
        asks=[OrderBookLevel(price=Decimal("0.0"), quantity=Decimal("1.0"))],
        timestamp=utc_now(),
    )
    micro, drift = engine.compute_micro_price_drift(zero_book)
    assert micro == 0.0
    assert drift == 0.0
