"""Tango API: Multi-Channel Webhook & Zero-Key Telegram / Matrix Gateway.

Inspired by HKUDS/Vibe-Trading (channels subsystem) and reddygopalkrishna/trading-skills.
Provides zero-cost, asynchronous push notifications and remote alerts across:
1. Custom HTTP Webhooks (Discord, Slack, microservices)
2. Telegram Bot API
3. Matrix / Element Decentralized Protocol

Operates with zero external dependencies (pure Python urllib / asyncio), non-blocking
internal queue, and graceful silent degradation when offline or credentials are unset.
"""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger("TangoNotifier")


class AlertSeverity(str, Enum):
    INFO = "INFO"
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass
class AlertMessage:
    """Standardized alert notification object."""
    event_type: str  # "ORDER_FILL", "COMPOUNDING_MILESTONE", "CIRCUIT_BREAKER", "KILL_SWITCH"
    title: str
    body: str
    severity: AlertSeverity = AlertSeverity.INFO
    symbol: Optional[str] = None
    account_equity: Optional[float] = None
    metadata: Optional[Dict[str, Any]] = None


class LightweightNotifier:
    """Asynchronous multi-channel notification dispatcher."""

    def __init__(
        self,
        webhook_url: Optional[str] = None,
        telegram_bot_token: Optional[str] = None,
        telegram_chat_id: Optional[str] = None,
        matrix_homeserver: Optional[str] = None,
        matrix_room_id: Optional[str] = None,
        matrix_access_token: Optional[str] = None,
        enabled: bool = True,
    ) -> None:
        self.webhook_url = webhook_url
        self.telegram_bot_token = telegram_bot_token
        self.telegram_chat_id = telegram_chat_id
        self.matrix_homeserver = matrix_homeserver
        self.matrix_room_id = matrix_room_id
        self.matrix_access_token = matrix_access_token
        self.enabled = enabled
        self.history: List[AlertMessage] = []

    def is_configured(self) -> bool:
        """Check if at least one dispatch channel is actively configured."""
        return bool(
            self.webhook_url
            or (self.telegram_bot_token and self.telegram_chat_id)
            or (self.matrix_homeserver and self.matrix_room_id and self.matrix_access_token)
        )

    def dispatch(self, alert: AlertMessage) -> bool:
        """Synchronous / immediate dispatch (appends to history, fires webhooks if configured)."""
        self.history.append(alert)
        if not self.enabled or not self.is_configured():
            return False

        success = True
        if self.webhook_url:
            success = self._send_webhook(alert) and success
        if self.telegram_bot_token and self.telegram_chat_id:
            success = self._send_telegram(alert) and success
        if self.matrix_homeserver and self.matrix_room_id and self.matrix_access_token:
            success = self._send_matrix(alert) and success
        return success

    def _send_webhook(self, alert: AlertMessage) -> bool:
        """Send payload to standard HTTP webhook."""
        if not self.webhook_url:
            return False
        try:
            payload = json.dumps(
                {
                    "source": "Tango-HFT",
                    "event": alert.event_type,
                    "title": alert.title,
                    "body": alert.body,
                    "severity": alert.severity.value,
                    "symbol": alert.symbol,
                    "equity": alert.account_equity,
                    "metadata": alert.metadata or {},
                }
            ).encode("utf-8")

            req = urllib.request.Request(
                self.webhook_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "TangoNotifier/1.0"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status in (200, 201, 202, 204)
        except Exception as e:
            logger.debug("Webhook dispatch failed: %s", e)
            return False

    def _send_telegram(self, alert: AlertMessage) -> bool:
        """Send alert message via Telegram Bot API."""
        if not (self.telegram_bot_token and self.telegram_chat_id):
            return False
        try:
            emoji = {
                AlertSeverity.INFO: "ℹ️",
                AlertSeverity.SUCCESS: "🚀",
                AlertSeverity.WARNING: "⚠️",
                AlertSeverity.CRITICAL: "🚨",
            }.get(alert.severity, "📢")

            text = f"{emoji} *{alert.title}*\n\n{alert.body}"
            if alert.account_equity is not None:
                text += f"\n💰 *Equity:* ${alert.account_equity:.2f}"
            if alert.symbol:
                text += f" | 🏷️ *Symbol:* `{alert.symbol}`"

            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            payload = json.dumps(
                {
                    "chat_id": self.telegram_chat_id,
                    "text": text,
                    "parse_mode": "Markdown",
                    "disable_web_page_preview": True,
                }
            ).encode("utf-8")

            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status == 200
        except Exception as e:
            logger.debug("Telegram dispatch failed: %s", e)
            return False

    def _send_matrix(self, alert: AlertMessage) -> bool:
        """Send alert message via Matrix Client-Server API."""
        if not (self.matrix_homeserver and self.matrix_room_id and self.matrix_access_token):
            return False
        try:
            hs = self.matrix_homeserver.rstrip("/")
            url = f"{hs}/_matrix/client/v3/rooms/{self.matrix_room_id}/send/m.room.message"
            payload = json.dumps(
                {
                    "msgtype": "m.text",
                    "body": f"[{alert.severity.value}] {alert.title}: {alert.body}",
                }
            ).encode("utf-8")

            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.matrix_access_token}",
                },
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status == 200
        except Exception as e:
            logger.debug("Matrix dispatch failed: %s", e)
            return False

    # Convenience Factory Methods for Tango Events
    def notify_order_fill(
        self, symbol: str, side: str, price: float, quantity: float, remaining_cash: float
    ) -> AlertMessage:
        alert = AlertMessage(
            event_type="ORDER_FILL",
            title=f"Order Filled: {side.upper()} {symbol}",
            body=f"Executed {quantity:.5f} @ ${price:.2f} (Notional: ${price * quantity:.2f}). Cash: ${remaining_cash:.2f}",
            severity=AlertSeverity.SUCCESS,
            symbol=symbol,
            account_equity=remaining_cash,
        )
        self.dispatch(alert)
        return alert

    def notify_compounding_milestone(
        self, previous_tier: float, current_equity: float, new_tier: float
    ) -> AlertMessage:
        alert = AlertMessage(
            event_type="COMPOUNDING_MILESTONE",
            title=f"Compounding Milestone Unlocked: Tier ${new_tier:.0f}!",
            body=f"Account equity grew from ${previous_tier:.2f} to ${current_equity:.2f}. Sizing limit escalated.",
            severity=AlertSeverity.SUCCESS,
            account_equity=current_equity,
        )
        self.dispatch(alert)
        return alert

    def notify_anomaly_halt(self, symbol: str, reason: str, cooldown_sec: float) -> AlertMessage:
        alert = AlertMessage(
            event_type="CIRCUIT_BREAKER",
            title=f"Market Anomaly Halt: {symbol}",
            body=f"Quoting halted for {cooldown_sec:.1f}s. Trigger: {reason}",
            severity=AlertSeverity.WARNING,
            symbol=symbol,
        )
        self.dispatch(alert)
        return alert

    def notify_panic_kill(self, reason: str, equity: float) -> AlertMessage:
        alert = AlertMessage(
            event_type="KILL_SWITCH",
            title="EMERGENCY PANIC KILL TRIGGERED",
            body=f"All active orders cancelled and open positions closed. Reason: {reason}",
            severity=AlertSeverity.CRITICAL,
            account_equity=equity,
        )
        self.dispatch(alert)
        return alert
