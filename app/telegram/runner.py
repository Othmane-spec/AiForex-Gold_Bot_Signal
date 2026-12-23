"""Production Telegram process wiring for the database-backed lifecycle."""

from collections.abc import Callable
from decimal import Decimal
from uuid import UUID

from app.config import Settings, get_settings
from app.database.session import session_scope
from app.performance.broker_history import BrokerClaim
from app.signals.lifecycle import SignalLifecycleService
from app.signals.repository import SqlAlchemySignalStore
from app.telegram.authorization import TelegramAuthorization
from app.telegram.bot import run_telegram_polling
from app.telegram.callbacks import CallbackHandler


class DatabaseLifecycle:
    """Open one transaction per Telegram lifecycle operation."""

    def __init__(self, settings: Settings) -> None:
        self._database_url = settings.require_database_url()
        self._allowed_actor_ids = frozenset(
            str(user_id) for user_id in settings.telegram_allowed_user_ids
        )

    def _run(self, operation: Callable[[SignalLifecycleService], None]) -> None:
        with session_scope(self._database_url) as session:
            operation(
                SignalLifecycleService(
                    SqlAlchemySignalStore(session),
                    allowed_actor_ids=self._allowed_actor_ids,
                )
            )

    def accept(self, signal_id: UUID, actor_id: str) -> None:
        self._run(lambda service: service.accept(signal_id, actor_id))

    def reject(self, signal_id: UUID, actor_id: str) -> None:
        self._run(lambda service: service.reject(signal_id, actor_id))

    def confirm_execution(self, signal_id: UUID, actor_id: str) -> None:
        self._run(lambda service: service.confirm_execution(signal_id, actor_id))

    def cancel(self, signal_id: UUID, actor_id: str) -> None:
        self._run(lambda service: service.cancel(signal_id, actor_id))

    def bind_execution(
        self, signal_id: UUID, actor_id: str, claim: BrokerClaim
    ) -> None:
        self._run(lambda service: service.bind_execution(signal_id, actor_id, claim))

    def report_closed(
        self,
        signal_id: UUID,
        actor_id: str,
        exit_price: Decimal,
        pnl: Decimal,
        r_multiple: Decimal,
        label: str,
    ) -> None:
        self._run(
            lambda service: service.report_closed(
                signal_id,
                actor_id,
                exit_price,
                pnl,
                r_multiple,
                label,
            )
        )


def main(settings: Settings | None = None) -> None:
    """Run Telegram polling with database-backed lifecycle callbacks."""
    current = settings or get_settings()
    token = current.telegram_bot_token
    if token is None:
        raise ValueError("BOT_TELEGRAM_BOT_TOKEN is required")
    authorization = TelegramAuthorization(set(current.telegram_allowed_user_ids))
    callback_handler = CallbackHandler(authorization, DatabaseLifecycle(current))
    run_telegram_polling(
        token.get_secret_value(),
        callback_handler,
        authorization=authorization,
    )


if __name__ == "__main__":
    main()
