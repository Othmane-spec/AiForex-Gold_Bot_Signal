"""Idempotent, rate-limited Telegram notification delivery and preferences."""

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic, sleep
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database.models.entities import NotificationDelivery, NotificationPreference
from app.telegram.authorization import TelegramAuthorization
from app.telegram.branding import TelegramBrandingService

logger = logging.getLogger(__name__)


class TelegramRateLimitError(RuntimeError):
    """Raised when Telegram returns HTTP 429 with an explicit Retry-After delay."""

    def __init__(
        self, retry_after_seconds: float, message: str = "Telegram rate limit"
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True, slots=True)
class NotificationTask:
    """Queued or synchronous notification unit."""

    event_key: str
    event_type: str
    chat_id: int
    html_text: str
    buttons: tuple[str, ...] = ()
    signal_id: UUID | None = None
    include_logo: bool = False
    reply_to_message_id: int | None = None


class NotificationPreferenceRepository:
    """Load and update singleton notification preferences."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def get_or_create(self, session: Session) -> NotificationPreference:
        pref = self.get_or_default(session)
        if pref not in session:
            session.add(pref)
            session.flush()
        return pref

    def get_or_default(self, session: Session) -> NotificationPreference:
        pref = session.scalar(
            select(NotificationPreference).where(
                NotificationPreference.singleton_key == "default"
            )
        )
        if pref is None:
            pref = NotificationPreference(
                singleton_key="default",
                enable_new_signal=True,
                enable_trade_live=True,
                enable_trade_progress=True,
                enable_trade_completed=True,
                enable_daily_report=True,
                enable_weekly_report=True,
                daily_report_time=self._settings.telegram_daily_report_time,
                weekly_report_day=self._settings.telegram_weekly_report_day,
                weekly_report_time=self._settings.telegram_weekly_report_time,
                timezone=self._settings.telegram_timezone,
                language=self._settings.telegram_language,
                logo_path=self._settings.telegram_logo_path,
                brand_name="XAUUSD Gold Signal Engine",
                updated_at=datetime.now(UTC),
            )
        return pref


class NotificationDeliveryManager:
    """Deliver Telegram messages with idempotency, rate limits, retries, and audit."""

    def __init__(
        self,
        sender: Any,
        authorization: TelegramAuthorization,
        branding: TelegramBrandingService | None = None,
        *,
        retries: int = 2,
        retry_delay_seconds: float = 0.5,
        rate_limit_per_second: float = 20.0,
        sleeper: Callable[[float], None] = sleep,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._sender = sender
        self._authorization = authorization
        self._branding = branding or TelegramBrandingService()
        self._retries = retries
        self._retry_delay_seconds = retry_delay_seconds
        self._min_interval = 1.0 / max(1.0, rate_limit_per_second)
        self._sleeper = sleeper
        self._clock = clock
        self._rate_lock = threading.Lock()
        self._last_sent_at: float = 0.0
        self._queue: queue.Queue[NotificationTask | None] = queue.Queue()
        self._worker: threading.Thread | None = None

    def is_enabled(self, pref: NotificationPreference, event_type: str) -> bool:
        """Check whether the given notification category is enabled."""
        mapping = {
            "NEW_SIGNAL": pref.enable_new_signal,
            "TRADE_LIVE": pref.enable_trade_live,
            "TRADE_PROGRESS": pref.enable_trade_progress,
            "TRADE_COMPLETED": pref.enable_trade_completed,
            "DAILY_REPORT": pref.enable_daily_report,
            "WEEKLY_REPORT": pref.enable_weekly_report,
            "TEST": True,
        }
        return mapping.get(event_type.upper(), True)

    def _acquire_rate_slot(self) -> None:
        with self._rate_lock:
            now = self._clock()
            elapsed = now - self._last_sent_at
            if self._last_sent_at > 0 and elapsed < self._min_interval:
                self._sleeper(self._min_interval - elapsed)
            self._last_sent_at = self._clock()

    def deliver(
        self,
        session: Session,
        task: NotificationTask,
        *,
        pref: NotificationPreference | None = None,
        now: datetime | None = None,
    ) -> str:
        """Deliver one notification idempotently. Returns SENT, SKIPPED, or FAILED."""
        current = now or datetime.now(UTC)
        self._authorization.require_authorized(task.chat_id)

        if pref is not None and not self.is_enabled(pref, task.event_type):
            return "SKIPPED"

        # Fast pre-check for duplicate event_key
        existing = session.scalar(
            select(NotificationDelivery).where(
                NotificationDelivery.event_key == task.event_key
            )
        )
        if existing is not None and existing.status == "SENT":
            return "SKIPPED"

        if existing is None:
            record = NotificationDelivery(
                event_key=task.event_key,
                event_type=task.event_type,
                signal_id=task.signal_id,
                chat_id=str(task.chat_id),
                reply_to_message_id=task.reply_to_message_id,
                status="PENDING",
                attempts=0,
                payload_preview=task.html_text[:500],
                created_at=current,
            )
            try:
                with session.begin_nested():
                    session.add(record)
                    session.flush()
            except IntegrityError:
                return "SKIPPED"
        else:
            record = existing
            record.reply_to_message_id = task.reply_to_message_id

        last_error: Exception | None = None
        for attempt in range(1, self._retries + 2):
            record.attempts += 1
            try:
                self._acquire_rate_slot()
                msg_id = self._branding.send_branded_message(
                    self._sender,
                    task.chat_id,
                    task.html_text,
                    task.buttons,
                    include_logo=task.include_logo,
                    reply_to_message_id=task.reply_to_message_id,
                )
                if isinstance(msg_id, int):
                    record.telegram_message_id = msg_id
                record.status = "SENT"
                record.last_error = None
                record.sent_at = datetime.now(UTC)
                session.flush()
                logger.info(
                    "telegram_notification_sent",
                    extra={
                        "event_key": task.event_key,
                        "event_type": task.event_type,
                        "chat_id": task.chat_id,
                        "telegram_message_id": record.telegram_message_id,
                        "reply_to_message_id": record.reply_to_message_id,
                        "attempts": record.attempts,
                    },
                )
                return "SENT"
            except TelegramRateLimitError as exc:
                last_error = exc
                if attempt <= self._retries:
                    self._sleeper(
                        max(exc.retry_after_seconds, self._retry_delay_seconds)
                    )
            except Exception as exc:
                last_error = exc
                if attempt <= self._retries:
                    backoff = self._retry_delay_seconds * (2 ** (attempt - 1))
                    self._sleeper(backoff)

        record.status = "FAILED"
        record.last_error = str(last_error) if last_error else "unknown error"
        session.flush()
        logger.error(
            "telegram_notification_failed event_key=%s "
            "event_type=%s chat_id=%s error=%s",
            task.event_key,
            task.event_type,
            task.chat_id,
            record.last_error,
        )
        return "FAILED"

    def get_original_signal_message_id(
        self,
        session: Session,
        signal_id: UUID,
        chat_id: int,
    ) -> int | None:
        """Return stored Telegram message_id for originating signal and chat."""
        return session.scalar(
            select(NotificationDelivery.telegram_message_id).where(
                NotificationDelivery.signal_id == signal_id,
                NotificationDelivery.chat_id == str(chat_id),
                NotificationDelivery.event_type == "NEW_SIGNAL",
                NotificationDelivery.status == "SENT",
                NotificationDelivery.telegram_message_id.is_not(None),
            )
        )

    def start_background_worker(self, session_factory: Callable[[], Session]) -> None:
        """Start an asynchronous background queue worker for non-blocking delivery."""
        if self._worker is not None and self._worker.is_alive():
            return

        def _loop() -> None:
            while True:
                item = self._queue.get()
                if item is None:
                    self._queue.task_done()
                    break
                try:
                    with session_factory() as session:
                        self.deliver(session, item)
                        session.commit()
                except Exception:
                    logger.exception(
                        "background telegram delivery error for %s", item.event_key
                    )
                finally:
                    self._queue.task_done()

        self._worker = threading.Thread(
            target=_loop, name="telegram-notification-worker", daemon=True
        )
        self._worker.start()

    def enqueue(self, task: NotificationTask) -> None:
        """Enqueue a notification task for asynchronous background delivery."""
        self._queue.put(task)

    def stop_background_worker(self) -> None:
        """Flush and stop the background delivery thread."""
        if self._worker is not None and self._worker.is_alive():
            self._queue.put(None)
            self._worker.join(timeout=5.0)
