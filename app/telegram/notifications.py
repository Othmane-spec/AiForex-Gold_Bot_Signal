"""Telegram signal and news notification services."""

import json
import logging
import mimetypes
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from time import sleep
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import NotificationDelivery, Signal
from app.telegram.authorization import TelegramAuthorization
from app.telegram.branding import TelegramBrandingService
from app.telegram.delivery import (
    NotificationDeliveryManager,
    NotificationTask,
    TelegramRateLimitError,
)
from app.telegram.formatter import TelegramMessageFormatter
from app.telegram.types import SignalNotification

logger = logging.getLogger(__name__)


class TelegramDeliveryError(RuntimeError):
    """Raised when Telegram delivery fails after exhausting all retries."""


class TelegramSender(Protocol):
    """Minimal message sender boundary."""

    def send_message(
        self, chat_id: int, text: str, buttons: tuple[str, ...]
    ) -> int | None:
        """Send a message with callback action identifiers."""


class HttpTelegramSender:
    """Telegram Bot HTTP API sender with HTML formatting, buttons, and branding."""

    def __init__(self, bot_token: Any) -> None:
        token_val = (
            bot_token.get_secret_value()
            if hasattr(bot_token, "get_secret_value")
            else str(bot_token)
        )
        self._base_url = f"https://api.telegram.org/bot{token_val}"
        self._url = f"{self._base_url}/sendMessage"
        self._photo_url = f"{self._base_url}/sendPhoto"

    @staticmethod
    def _build_reply_markup(buttons: tuple[str, ...]) -> dict[str, Any] | None:
        if not buttons:
            return None
        keyboard = [
            [{"text": b.split(":")[-1].replace("_", " ").title(), "callback_data": b}]
            for b in buttons
        ]
        return {"inline_keyboard": keyboard}

    @staticmethod
    def _build_reply_parameters(
        chat_id: int, reply_to_message_id: int | None
    ) -> dict[str, Any] | None:
        if reply_to_message_id is None:
            return None
        return {
            "message_id": reply_to_message_id,
            "chat_id": chat_id,
            "allow_sending_without_reply": False,
        }

    @staticmethod
    def _execute_request(req: urllib.request.Request) -> int | None:
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read()
                if resp.status >= 400:
                    raise RuntimeError(f"telegram api error: status {resp.status}")
                if raw:
                    parsed = json.loads(raw.decode("utf-8"))
                    msg_id = parsed.get("result", {}).get("message_id")
                    if msg_id is not None:
                        return int(msg_id)
                raise TelegramDeliveryError("Telegram did not confirm a message ID")
        except urllib.error.HTTPError as exc:
            body_bytes = exc.read()
            body_text = (
                body_bytes.decode("utf-8", errors="replace") if body_bytes else ""
            )
            if exc.code == 429:
                retry_after = 1.0
                try:
                    parsed = json.loads(body_text)
                    retry_after = float(
                        parsed.get("parameters", {}).get("retry_after", 1.0)
                    )
                except Exception:
                    pass
                raise TelegramRateLimitError(
                    retry_after, f"telegram 429: {body_text}"
                ) from exc
            raise RuntimeError(f"telegram api error {exc.code}: {body_text}") from exc

    def send_message(
        self,
        chat_id: int,
        text: str,
        buttons: tuple[str, ...] = (),
        *,
        reply_to_message_id: int | None = None,
    ) -> int | None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        markup = self._build_reply_markup(buttons)
        if markup is not None:
            payload["reply_markup"] = markup
        reply_params = self._build_reply_parameters(chat_id, reply_to_message_id)
        if reply_params is not None:
            payload["reply_parameters"] = reply_params
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        return self._execute_request(req)

    def send_photo(
        self,
        chat_id: int,
        photo_path: Path,
        caption: str,
        buttons: tuple[str, ...] = (),
        *,
        reply_to_message_id: int | None = None,
    ) -> int | None:
        """Send an image file with an HTML caption using multipart/form-data."""
        boundary = f"----AntigravityBoundary{uuid.uuid4().hex}"
        mime_type = mimetypes.guess_type(photo_path.name)[0] or "image/png"
        fields: dict[str, str] = {
            "chat_id": str(chat_id),
            "caption": caption,
            "parse_mode": "HTML",
        }
        markup = self._build_reply_markup(buttons)
        if markup is not None:
            fields["reply_markup"] = json.dumps(markup)
        reply_params = self._build_reply_parameters(chat_id, reply_to_message_id)
        if reply_params is not None:
            fields["reply_parameters"] = json.dumps(reply_params)

        parts: list[bytes] = []
        for name, value in fields.items():
            parts.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                    f"{value}\r\n"
                ).encode()
            )
        photo_bytes = photo_path.read_bytes()
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="photo"; '
                f'filename="{photo_path.name}"\r\n'
                f"Content-Type: {mime_type}\r\n\r\n"
            ).encode()
            + photo_bytes
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)

        req = urllib.request.Request(
            self._photo_url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        return self._execute_request(req)


class SignalNotificationService:
    """Format and send a signal with HTML branding without changing its lifecycle."""

    def __init__(
        self,
        sender: TelegramSender,
        authorization: TelegramAuthorization,
        *,
        retries: int = 2,
        retry_delay_seconds: float = 0.5,
        sleeper: Callable[[float], None] = sleep,
        formatter: TelegramMessageFormatter | None = None,
        branding: TelegramBrandingService | None = None,
    ) -> None:
        if retries < 0:
            raise ValueError("retries must not be negative")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds must not be negative")
        self._sender = sender
        self._authorization = authorization
        self._retries = retries
        self._retry_delay_seconds = retry_delay_seconds
        self._sleeper = sleeper
        self._formatter = formatter or TelegramMessageFormatter()
        self._branding = branding or TelegramBrandingService()

    def retry_failed(
        self, session: Session, chat_ids: tuple[int, ...], now: datetime
    ) -> None:
        """Retry recent failed signal deliveries while the signal is actionable."""
        manager = self._delivery_manager()
        failures = session.execute(
            select(NotificationDelivery, Signal)
            .join(Signal, Signal.id == NotificationDelivery.signal_id)
            .where(
                NotificationDelivery.event_type == "NEW_SIGNAL",
                NotificationDelivery.status == "FAILED",
                NotificationDelivery.chat_id.in_(tuple(map(str, chat_ids))),
                NotificationDelivery.attempts < 6,
                Signal.status.in_(("VALIDATED", "SENT")),
                Signal.expires_at > now,
            )
            .order_by(NotificationDelivery.created_at)
            .limit(20)
            .with_for_update(of=NotificationDelivery, skip_locked=True)
        ).all()
        for delivery, signal in failures:
            text = (signal.performance_metadata or {}).get("telegram_retry_html")
            if not isinstance(text, str):
                continue
            manager.deliver(
                session,
                NotificationTask(
                    event_key=delivery.event_key,
                    event_type="NEW_SIGNAL",
                    chat_id=int(delivery.chat_id),
                    html_text=text,
                    signal_id=signal.id,
                    include_logo=True,
                ),
                now=now,
            )
            if all(
                manager.get_original_signal_message_id(session, signal.id, chat_id)
                is not None
                for chat_id in chat_ids
            ):
                signal.status = "SENT"
                metadata = dict(signal.performance_metadata or {})
                metadata.pop("telegram_retry_html", None)
                signal.performance_metadata = metadata

    def _delivery_manager(self) -> NotificationDeliveryManager:
        return NotificationDeliveryManager(
            self._sender,
            self._authorization,
            branding=self._branding,
            retries=self._retries,
            retry_delay_seconds=self._retry_delay_seconds,
            sleeper=self._sleeper,
        )

    def send_signal(
        self,
        chat_id: int,
        signal: SignalNotification,
        *,
        session: Session | None = None,
    ) -> int | None:
        """Send a complete signal to an authorized user and persist message_id."""
        self._authorization.require_authorized(chat_id)
        text = self._formatter.format_new_signal(signal)
        buttons: tuple[str, ...] = ()

        if session is not None:
            manager = self._delivery_manager()
            status = manager.deliver(
                session,
                NotificationTask(
                    event_key=f"new-signal:{signal.signal_id}:{chat_id}",
                    event_type="NEW_SIGNAL",
                    chat_id=chat_id,
                    html_text=text,
                    buttons=buttons,
                    signal_id=signal.signal_id,
                    include_logo=True,
                ),
            )
            if status == "FAILED":
                stored_signal = session.get(Signal, signal.signal_id)
                if stored_signal is not None:
                    stored_signal.performance_metadata = {
                        **(stored_signal.performance_metadata or {}),
                        "telegram_retry_html": text,
                    }
                raise TelegramDeliveryError(
                    f"failed to deliver signal {signal.signal_id} to chat {chat_id}"
                )
            return manager.get_original_signal_message_id(
                session,
                signal.signal_id,
                chat_id,
            )

        last_error: Exception | None = None
        for attempt in range(1, self._retries + 2):
            try:
                msg_id = self._branding.send_branded_message(
                    self._sender,
                    chat_id,
                    text,
                    buttons,
                    include_logo=True,
                )
                return msg_id if isinstance(msg_id, int) else None
            except TelegramRateLimitError as exc:
                last_error = exc
                if attempt <= self._retries:
                    self._sleeper(
                        max(exc.retry_after_seconds, self._retry_delay_seconds)
                    )
            except Exception as exc:
                last_error = exc
                if attempt <= self._retries:
                    logger.warning(
                        "Telegram send_signal attempt %d/%d failed: %s; "
                        "retrying in %ss",
                        attempt,
                        self._retries + 1,
                        exc,
                        self._retry_delay_seconds,
                    )
                    self._sleeper(self._retry_delay_seconds)

        logger.error(
            "Telegram send_signal failed for chat_id=%s signal_id=%s after %d attempts",
            chat_id,
            signal.signal_id,
            self._retries + 1,
        )
        raise TelegramDeliveryError(
            f"failed to deliver signal {signal.signal_id} "
            f"to chat {chat_id}: {last_error}"
        ) from last_error


class NewsNotificationService:
    """Send dedicated XAU/USD economic news and fundamental status notifications."""

    def __init__(
        self,
        sender: TelegramSender,
        authorization: TelegramAuthorization,
        *,
        retries: int = 2,
        retry_delay_seconds: float = 0.5,
        sleeper: Callable[[float], None] = sleep,
    ) -> None:
        self._sender = sender
        self._authorization = authorization
        self._retries = retries
        self._retry_delay_seconds = retry_delay_seconds
        self._sleeper = sleeper

    def send_news_alert(
        self,
        chat_id: int,
        *,
        event_title: str,
        impact: str,
        currency: str = "USD",
        previous: str | None = None,
        forecast: str | None = None,
        actual: str | None = None,
        fundamental_bias: str = "NEUTRAL",
        news_risk: str = "HIGH",
        trading_status: str = "BLOCKED",
        reason: str = "Upcoming high-impact US macroeconomic data.",
        next_review: str = "After release and market stabilization.",
    ) -> None:
        """Format and dispatch the gold economic news alert."""
        self._authorization.require_authorized(chat_id)
        impact_icon = (
            "🔴 HIGH"
            if "HIGH" in impact.upper()
            else ("🟠 MEDIUM" if "MED" in impact.upper() else "🟡 LOW")
        )
        status_icon = (
            "⛔ BLOCKED" if "BLOCK" in trading_status.upper() else "⚠️ RESTRICTED"
        )
        text = (
            "🚨 <b>XAU/USD ECONOMIC NEWS ALERT</b>\n\n"
            f"Event: <b>{event_title}</b>\n"
            f"Currency: {currency}\n"
            f"Impact: {impact_icon}\n\n"
            f"Previous: {previous or 'N/A'}\n"
            f"Forecast: {forecast or 'N/A'}\n"
            f"Actual: {actual or 'Pending ⏳'}\n\n"
            f"Gold Fundamental Bias: <b>{fundamental_bias}</b>\n"
            f"News Risk: {news_risk}\n\n"
            f"Trading Status: <b>{status_icon}</b>\n\n"
            f"Reason: {reason}\n\n"
            f"Next Review: {next_review}"
        )
        self._send_raw(chat_id, text)

    def send_trading_resumed(
        self,
        chat_id: int,
        *,
        event_title: str,
        actual: str | None = None,
        forecast: str | None = None,
        previous: str | None = None,
        macro_impact: str = "Neutral Fed expectation",
        fundamental_bias: str = "NEUTRAL GOLD",
        spread: str = "Normal",
        volatility_status: str = "STABILIZED",
    ) -> None:
        """Notify that market stabilization passed and trading is resumed."""
        self._authorization.require_authorized(chat_id)
        actual_line = (
            f"Actual: {actual} (Forecast: {forecast or 'N/A'}, "
            f"Previous: {previous or 'N/A'})\n"
            if actual
            else ""
        )
        text = (
            "✅ <b>XAU/USD TRADING RESUMED</b>\n\n"
            f"Event Passed: <b>{event_title}</b>\n"
            + actual_line
            + f"Macro Impact: {macro_impact}\n\n"
            f"Gold Fundamental Bias: <b>{fundamental_bias}</b>\n"
            f"Market Volatility: {volatility_status} (Spread: {spread})\n"
            "Trading Status: 🟢 <b>ACTIVE</b>\n\n"
            "Technical scanning resumed on M15 / H1."
        )
        self._send_raw(chat_id, text)

    def send_fundamental_bias_change(
        self,
        chat_id: int,
        *,
        old_bias: str,
        new_bias: str,
        net_score: int,
        trigger_event: str,
        reason: str,
    ) -> None:
        """Notify when aggregate fundamental outlook for Gold shifts."""
        self._authorization.require_authorized(chat_id)
        icon = (
            "🟢" if "BULLISH" in new_bias else ("🔴" if "BEARISH" in new_bias else "⚪")
        )
        text = (
            f"📊 <b>XAU/USD FUNDAMENTAL BIAS UPDATE</b>\n\n"
            f"Shift: {old_bias} ➔ {icon} <b>{new_bias}</b>\n"
            f"Macro Sentiment Score: <b>{net_score:+d}/100</b>\n"
            f"Trigger Event: {trigger_event}\n\n"
            f"Analysis: {reason}"
        )
        self._send_raw(chat_id, text)

    def _send_raw(self, chat_id: int, text: str) -> None:
        last_error: Exception | None = None
        for attempt in range(1, self._retries + 2):
            try:
                self._sender.send_message(chat_id, text, ())
                return
            except Exception as exc:
                last_error = exc
                if attempt <= self._retries:
                    self._sleeper(self._retry_delay_seconds)
        logger.error("Failed to send news notification to %s: %s", chat_id, last_error)
