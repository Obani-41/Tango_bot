"""Unit tests for LightweightNotifier (Upgrade Package 5)."""

from unittest.mock import MagicMock, patch
import pytest
from tango.api.lightweight_notifier import AlertMessage, AlertSeverity, LightweightNotifier


def test_notifier_unconfigured_silent_fallback():
    notifier = LightweightNotifier()
    assert not notifier.is_configured()

    # Even unconfigured, dispatching records to history without crashing or raising exceptions
    alert = notifier.notify_order_fill("BTC/USDT", "buy", 50000.0, 0.00012, 29.50)
    assert len(notifier.history) == 1
    assert alert.event_type == "ORDER_FILL"
    assert alert.severity == AlertSeverity.SUCCESS


def test_notifier_all_event_types():
    notifier = LightweightNotifier()

    a1 = notifier.notify_order_fill("BTC/USDT", "buy", 60000.0, 0.0001, 30.0)
    a2 = notifier.notify_compounding_milestone(30.0, 52.40, 50.0)
    a3 = notifier.notify_anomaly_halt("BTC/USDT", "Spread blowout 60 bps", 10.0)
    a4 = notifier.notify_panic_kill("Manual panic button", 31.20)

    assert len(notifier.history) == 4
    assert a1.event_type == "ORDER_FILL"
    assert a2.event_type == "COMPOUNDING_MILESTONE"
    assert a3.event_type == "CIRCUIT_BREAKER"
    assert a4.event_type == "KILL_SWITCH"
    assert a4.severity == AlertSeverity.CRITICAL


@patch("urllib.request.urlopen")
def test_notifier_webhook_dispatch(mock_urlopen):
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp

    notifier = LightweightNotifier(webhook_url="https://hooks.slack.com/services/test")
    assert notifier.is_configured()

    alert = AlertMessage(
        event_type="TEST",
        title="Test Alert",
        body="Testing webhook",
        severity=AlertSeverity.INFO,
    )
    success = notifier.dispatch(alert)
    assert success is True
    assert mock_urlopen.called


@patch("urllib.request.urlopen")
def test_notifier_telegram_dispatch(mock_urlopen):
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp

    notifier = LightweightNotifier(telegram_bot_token="fake_token", telegram_chat_id="1234567")
    assert notifier.is_configured()

    alert = AlertMessage(
        event_type="TEST",
        title="Test Alert",
        body="Testing telegram",
        severity=AlertSeverity.SUCCESS,
    )
    success = notifier.dispatch(alert)
    assert success is True
    assert mock_urlopen.called
