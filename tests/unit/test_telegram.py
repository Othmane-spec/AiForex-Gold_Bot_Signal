"""Telegram notification and callback tests."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.telegram.authorization import TelegramAuthorization
from app.telegram.bot import create_telegram_application
from app.telegram.callbacks import CallbackHandler, parse_close_details
from app.telegram.notifications import SignalNotificationService
from app.telegram.types import SignalNotification


class FakeSender:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str, tuple[str, ...]]] = []

    def send_message(self, chat_id: int, text: str, buttons: tuple[str, ...]) -> None:
        self.messages.append((chat_id, text, buttons))


class FakeLifecycle:
    def __init__(self) -> None:
        self.actions: list[tuple[str, str]] = []
        self.closed: tuple[object, str, Decimal, Decimal, Decimal, str] | None = None

    def accept(self, signal_id: object, actor_id: str) -> None:
        self.actions.append(("accept", actor_id))

    def reject(self, signal_id: object, actor_id: str) -> None:
        self.actions.append(("reject", actor_id))

    def confirm_execution(self, signal_id: object, actor_id: str) -> None:
        self.actions.append(("confirm_execution", actor_id))

    def report_closed(
        self,
        signal_id: object,
        actor_id: str,
        exit_price: Decimal,
        pnl: Decimal,
        r_multiple: Decimal,
        label: str,
    ) -> None:
        self.actions.append(("report_closed", actor_id))
        self.closed = (signal_id, actor_id, exit_price, pnl, r_multiple, label)


def _signal() -> SignalNotification:
    return SignalNotification(
        signal_id=uuid4(),
        symbol="XAUUSD",
        direction="BUY",
        timeframe="M15",
        entry_min=Decimal("2000"),
        entry_max=Decimal("2001"),
        stop_loss=Decimal("1990"),
        take_profit=Decimal("2020"),
        risk_reward=Decimal("2"),
        market_context="H1 bullish",
        ai_consensus="BUY/BUY",
        risk_validation="VALID",
        generated_at=datetime.now(UTC),
        expires_at=datetime.now(UTC),
    )


def test_notification_contains_distinct_manual_actions() -> None:
    sender = FakeSender()
    SignalNotificationService(sender, TelegramAuthorization({42})).send_signal(
        42, _signal()
    )

    assert len(sender.messages) == 1
    assert "XAUUSD" in sender.messages[0][1]
    assert "BUY" in sender.messages[0][1]
    assert "M15" in sender.messages[0][1]
    assert "NEW TRADING SIGNAL" in sender.messages[0][1]
    assert sender.messages[0][2] == ()


def test_unauthorized_callback_is_rejected() -> None:
    result = CallbackHandler(
        TelegramAuthorization({42}), FakeLifecycle()
    ).handle(7, f"signal:{uuid4()}:accept")

    assert not result.accepted
    assert result.reason == "unauthorized user"


def test_callback_delegates_acceptance_without_implying_execution() -> None:
    lifecycle = FakeLifecycle()
    signal_id = uuid4()
    result = CallbackHandler(
        TelegramAuthorization({42}), lifecycle
    ).handle(42, f"signal:{signal_id}:accept")

    assert result.accepted
    assert lifecycle.actions == [("accept", "42")]
    assert all(action != "confirm_execution" for action, _ in lifecycle.actions)


def test_report_closed_callback_defers_until_details_are_collected() -> None:
    lifecycle = FakeLifecycle()
    signal_id = uuid4()
    result = CallbackHandler(
        TelegramAuthorization({42}), lifecycle
    ).handle(42, f"signal:{signal_id}:report_closed")

    assert result.accepted
    assert result.signal_id == signal_id
    assert lifecycle.actions == []


def test_complete_close_delegates_all_outcome_details() -> None:
    lifecycle = FakeLifecycle()
    signal_id = uuid4()
    handler = CallbackHandler(TelegramAuthorization({42}), lifecycle)

    handler.complete_close(
        42, signal_id, Decimal("2010"), Decimal("50"), Decimal("2"), "WIN"
    )

    assert lifecycle.closed == (
        signal_id,
        "42",
        Decimal("2010"),
        Decimal("50"),
        Decimal("2"),
        "WIN",
    )


def test_close_details_are_parsed_and_validated() -> None:
    assert parse_close_details("2010 50 2 WIN") == (
        Decimal("2010"),
        Decimal("50"),
        Decimal("2"),
        "WIN",
    )
    with pytest.raises(ValueError, match="expected"):
        parse_close_details("2010 50")
    with pytest.raises(ValueError, match="positive"):
        parse_close_details("0 50 2 WIN")


def test_invalid_callback_is_rejected() -> None:
    with pytest.raises(PermissionError):
        service = SignalNotificationService(
            FakeSender(), TelegramAuthorization({42})
        )
        service.send_signal(7, _signal())


def test_empty_telegram_token_is_rejected_before_optional_import() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        create_telegram_application("", CallbackHandler(
            TelegramAuthorization({42}), FakeLifecycle()
        ))


def test_command_authorization_replies_without_telegram_dependency() -> None:
    from app.telegram.bot import _authorized_user_id

    class Message:
        def __init__(self) -> None:
            self.replies: list[str] = []

        async def reply_text(self, text: str) -> None:
            self.replies.append(text)

    class User:
        id = 7

    class Update:
        effective_user = User()
        message = Message()

    update = Update()
    result = asyncio.run(
        _authorized_user_id(update, TelegramAuthorization({42}))
    )

    assert result is None
    assert update.message.replies == ["Unauthorized user."]


def test_notification_service_retries_transient_failure() -> None:
    from app.telegram.notifications import TelegramDeliveryError

    attempts = 0
    sleeps: list[float] = []

    class FlakySender:
        def send_message(self, chat_id: int, text: str, buttons: tuple[str, ...]) -> None:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ConnectionError("transient network blip")

    service = SignalNotificationService(
        FlakySender(),
        TelegramAuthorization({42}),
        retries=2,
        retry_delay_seconds=0.1,
        sleeper=sleeps.append,
    )
    service.send_signal(42, _signal())

    assert attempts == 2
    assert sleeps == [0.1]


def test_notification_service_raises_delivery_error_after_all_retries() -> None:
    from app.telegram.notifications import TelegramDeliveryError

    attempts = 0

    class FailingSender:
        def send_message(self, chat_id: int, text: str, buttons: tuple[str, ...]) -> None:
            nonlocal attempts
            attempts += 1
            raise ConnectionError("persistent telegram downtime")

    service = SignalNotificationService(
        FailingSender(),
        TelegramAuthorization({42}),
        retries=2,
        retry_delay_seconds=0.01,
        sleeper=lambda s: None,
    )

    with pytest.raises(TelegramDeliveryError, match="persistent telegram downtime"):
        service.send_signal(42, _signal())

    assert attempts == 3
