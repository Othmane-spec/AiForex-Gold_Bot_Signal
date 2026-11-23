"""Telegram signal notification service."""

import logging
from collections.abc import Callable
from time import sleep
from typing import Any, Protocol

from app.telegram.authorization import TelegramAuthorization
from app.telegram.types import SignalNotification

logger = logging.getLogger(__name__)


class TelegramDeliveryError(RuntimeError):
    """Raised when Telegram delivery fails after exhausting all retries."""


class TelegramSender(Protocol):
    """Minimal message sender boundary."""

    def send_message(self, chat_id: int, text: str, buttons: tuple[str, ...]) -> None:
        """Send a message with callback action identifiers."""


class HttpTelegramSender:
    """Minimal Telegram sender using Telegram Bot HTTP API."""

    def __init__(self, bot_token: Any) -> None:
        token_val = (
            bot_token.get_secret_value()
            if hasattr(bot_token, "get_secret_value")
            else str(bot_token)
        )
        self._url = f"https://api.telegram.org/bot{token_val}/sendMessage"

    def send_message(self, chat_id: int, text: str, buttons: tuple[str, ...]) -> None:
        import json
        import urllib.request

        keyboard = [
            [{"text": b.split(":")[-1].replace("_", " ").title(), "callback_data": b}]
            for b in buttons
        ]
        payload = {
            "chat_id": chat_id,
            "text": text,
            "reply_markup": {"inline_keyboard": keyboard},
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"telegram api error: status {resp.status}")


class SignalNotificationService:
    """Format and send a signal without changing its lifecycle."""

    def __init__(
        self,
        sender: TelegramSender,
        authorization: TelegramAuthorization,
        *,
        retries: int = 2,
        retry_delay_seconds: float = 0.5,
        sleeper: Callable[[float], None] = sleep,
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

    def send_signal(self, chat_id: int, signal: SignalNotification) -> None:
        """Send a complete signal to an authorized user with bounded retries."""
        self._authorization.require_authorized(chat_id)
        if signal.strategy_name:
            reasons_block = "\n".join(f"- {r}" for r in signal.reasons) if signal.reasons else f"- {signal.market_context}"
            conf_str = f"{signal.confidence_score}/100" if signal.confidence_score is not None else "N/A"
            regime_str = signal.market_regime.replace("_", " ") if signal.market_regime else signal.market_context
            text = (
                f"{signal.symbol} - {signal.direction}\n\n"
                f"Strategy: {signal.strategy_name.replace('_', ' ')}\n"
                f"Timeframe: {signal.timeframe}\n"
                f"Market Regime: {regime_str}\n\n"
                f"Entry: {signal.entry_max if signal.direction == 'BUY' else signal.entry_min}\n"
                f"Stop Loss: {signal.stop_loss}\n"
                f"Trading Session: {signal.trading_session or 'N/A'}\n\n"
                f"Take Profit Targets:\n"
                f"TP1: {signal.take_profit_1 or signal.take_profit} (1:{signal.rr_1 or signal.risk_reward})\n"
                f"TP2: {signal.take_profit_2 or signal.take_profit} (1:{signal.rr_2 or signal.risk_reward})\n"
                + (
                    f"TP3: {signal.take_profit_3} (1:{signal.rr_3})\n\n"
                    if signal.take_profit_3 is not None
                    else "\n"
                )
                + (
                    "Trade Management:\n"
                    + "\n".join(f"- {note}" for note in signal.trade_management_notes)
                    + "\n\n"
                    if signal.trade_management_notes
                    else ""
                )
                + f"Risk/Reward: 1:{signal.risk_reward}\n"
                f"Confluence Score: {conf_str}\n\n"
                f"Reasons:\n{reasons_block}\n\n"
                f"Risk Validation:\n{signal.risk_validation}\n"
                f"AI Context: {signal.ai_consensus}\n"
                f"ID: {signal.signal_id}"
            )
        else:
            text = (
                f"Signal {signal.signal_id}\n"
                f"{signal.symbol} {signal.direction} {signal.timeframe}\n"
                f"Entry: {signal.entry_min} - {signal.entry_max}\n"
                f"SL: {signal.stop_loss} | TP: {signal.take_profit}\n"
                f"RR: {signal.risk_reward}\n"
                f"Context: {signal.market_context}\n"
                f"AI consensus: {signal.ai_consensus}\n"
                f"Risk: {signal.risk_validation}\n"
                f"Generated: {signal.generated_at.isoformat()}\n"
                f"Expires: {signal.expires_at.isoformat()}"
            )
        buttons = (
            f"signal:{signal.signal_id}:accept",
            f"signal:{signal.signal_id}:reject",
            f"signal:{signal.signal_id}:confirm_execution",
            f"signal:{signal.signal_id}:report_closed",
        )

        last_error: Exception | None = None
        for attempt in range(1, self._retries + 2):
            try:
                self._sender.send_message(chat_id, text, buttons)
                return
            except Exception as exc:
                last_error = exc
                if attempt <= self._retries:
                    logger.warning(
                        "Telegram send_signal attempt %d/%d failed: %s; retrying in %ss",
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
            f"failed to deliver signal {signal.signal_id} to chat {chat_id}: {last_error}"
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
        impact_icon = "🔴 HIGH" if "HIGH" in impact.upper() else ("🟠 MEDIUM" if "MED" in impact.upper() else "🟡 LOW")
        status_icon = "⛔ BLOCKED" if "BLOCK" in trading_status.upper() else "⚠️ RESTRICTED"
        text = (
            "🚨 XAU/USD ECONOMIC NEWS ALERT\n\n"
            f"Event: {event_title}\n"
            f"Currency: {currency}\n"
            f"Impact: {impact_icon}\n\n"
            f"Previous: {previous or 'N/A'}\n"
            f"Forecast: {forecast or 'N/A'}\n"
            f"Actual: {actual or 'Pending ⏳'}\n\n"
            f"Gold Fundamental Bias: {fundamental_bias}\n"
            f"News Risk: {news_risk}\n\n"
            f"Trading Status: {status_icon}\n\n"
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
        """Notify that market stabilization checks have passed and trading is resumed."""
        self._authorization.require_authorized(chat_id)
        text = (
            "✅ XAU/USD TRADING RESUMED\n\n"
            f"Event Passed: {event_title}\n"
            + (
                f"Actual: {actual} (Forecast: {forecast or 'N/A'}, Previous: {previous or 'N/A'})\n"
                if actual
                else ""
            )
            + f"Macro Impact: {macro_impact}\n\n"
            f"Gold Fundamental Bias: {fundamental_bias}\n"
            f"Market Volatility: {volatility_status} (Spread: {spread})\n"
            "Trading Status: 🟢 ACTIVE\n\n"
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
        icon = "🟢" if "BULLISH" in new_bias else ("🔴" if "BEARISH" in new_bias else "⚪")
        text = (
            f"📊 XAU/USD FUNDAMENTAL BIAS UPDATE\n\n"
            f"Shift: {old_bias} ➔ {icon} {new_bias}\n"
            f"Macro Sentiment Score: {net_score:+d}/100\n"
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

