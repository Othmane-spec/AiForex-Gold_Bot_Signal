"""Runnable python-telegram-bot application adapter."""

import asyncio
import importlib
import logging
from typing import Any, Protocol
from uuid import UUID

from app.signals.state import SignalLifecycleError
from app.telegram.authorization import TelegramAuthorization
from app.telegram.callbacks import (
    CallbackHandler,
    parse_close_details,
    parse_position_details,
)

logger = logging.getLogger(__name__)


class TelegramStatusProvider(Protocol):
    """Read-only status summary used by the Telegram status command."""

    def __call__(self, user_id: int) -> str:
        """Return a user-safe status summary."""


def create_telegram_application(
    token: str,
    callback_handler: CallbackHandler,
    *,
    authorization: TelegramAuthorization | None = None,
    status_provider: TelegramStatusProvider | None = None,
) -> Any:
    """Create a polling-ready application with commands and lifecycle callbacks."""
    if not token:
        raise ValueError("Telegram token must not be empty")
    try:
        telegram_module = importlib.import_module("telegram")
        telegram_ext = importlib.import_module("telegram.ext")
        inline_keyboard_markup = telegram_module.InlineKeyboardMarkup
        application_type = telegram_ext.Application
        callback_query_handler = telegram_ext.CallbackQueryHandler
        command_handler = telegram_ext.CommandHandler
    except ImportError as exc:
        raise RuntimeError("python-telegram-bot package is not installed") from exc
    application = application_type.builder().token(token).build()
    configured_authorization = authorization or _authorization_from_handler(
        callback_handler
    )

    async def command_start(update: Any, context: Any) -> None:
        del context
        if not await _authorize_update(update, configured_authorization):
            return
        await update.message.reply_text(
            "AI Forex & Gold Bot is online. Signals remain manual; no automatic orders."
        )

    async def command_help(update: Any, context: Any) -> None:
        del context
        if not await _authorize_update(update, configured_authorization):
            return
        await update.message.reply_text(
            "/start - bot status\n/status - operational status\n"
            "/chatid - show this chat ID (admins only)\n"
            "/position - declare an MT5 position\n"
            "/report_close - report a closure for verification\n"
            "/cancel_signal - cancel an unexecuted signal\n/help - commands"
        )

    async def command_status(update: Any, context: Any) -> None:
        del context
        user_id = await _authorized_user_id(update, configured_authorization)
        if user_id is None:
            return
        message = (
            status_provider(user_id)
            if status_provider is not None
            else (
                "Bot is online. Market-data and signal status are available "
                "to the backend."
            )
        )
        await update.message.reply_text(message)

    async def command_chat_id(update: Any, context: Any) -> None:
        del context
        user_id = await _authorized_user_id(update, configured_authorization)
        if user_id is None:
            return
        chat = update.effective_chat
        if chat is None:
            return
        await update.message.reply_text(f"Chat ID: {chat.id}")

    async def callback_query(update: Any, context: Any) -> None:
        del context
        query = update.callback_query
        if query is None or query.from_user is None or not query.data:
            return
        try:
            result = callback_handler.handle(query.from_user.id, query.data)
        except SignalLifecycleError as exc:
            logger.warning("Telegram lifecycle action rejected: %s", exc)
            await query.answer(f"Action rejected: {exc}", show_alert=True)
            return
        if result.accepted:
            if result.action == "report_closed" and result.signal_id is not None:
                await query.answer("Closure details required.")
                if query.message is not None:
                    await query.message.reply_text(
                        f"Send /report_close {result.signal_id} "
                        "exit_price pnl r_multiple label. "
                        "The declaration is pending broker verification."
                    )
                return
            await query.answer("Action recorded.")
            if query.message is not None:
                if result.action == "accept" and result.signal_id is not None:
                    await query.message.reply_text(
                        f"Accepted (no execution confirmed). After a manual execution, "
                        f"use /position {result.signal_id} account_key position_id "
                        "opened_utc entry volume initial_risk currency."
                    )
                await query.edit_message_reply_markup(
                    reply_markup=inline_keyboard_markup([])
                )
        else:
            await query.answer(result.reason, show_alert=True)

    async def close_details(update: Any, context: Any) -> None:
        user_id = await _authorized_user_id(update, configured_authorization)
        if user_id is None:
            return
        try:
            if not context.args:
                raise ValueError("signal identifier required")
            signal_id = UUID(context.args[0])
            details = parse_close_details(" ".join(context.args[1:]))
            callback_handler.complete_close(user_id, signal_id, *details)
        except (ValueError, SignalLifecycleError) as exc:
            logger.warning("Telegram close report rejected: %s", exc)
            await update.message.reply_text(
                f"Closure rejected: {exc}. Expected: /report_close signal_id "
                "exit_price pnl r_multiple label"
            )
            return
        await update.message.reply_text("Closure reported. Awaiting MT5 verification.")

    async def position_details(update: Any, context: Any) -> None:
        user_id = await _authorized_user_id(update, configured_authorization)
        if user_id is None:
            return
        try:
            signal_id, claim = parse_position_details(" ".join(context.args or []))
            callback_handler.complete_position(user_id, signal_id, claim)
        except (ValueError, SignalLifecycleError):
            await update.message.reply_text(
                "Position declaration rejected. Expected: /position signal_id "
                "account_key position_id opened_utc entry volume initial_risk currency"
            )
            return
        await update.message.reply_text("Position declared. Awaiting MT5 verification.")

    async def cancel_signal(update: Any, context: Any) -> None:
        user_id = await _authorized_user_id(update, configured_authorization)
        if user_id is None:
            return
        try:
            signal_id = UUID(context.args[0])
            result = callback_handler.handle(user_id, f"signal:{signal_id}:cancel")
            await update.message.reply_text(result.reason)
        except (ValueError, IndexError, SignalLifecycleError):
            await update.message.reply_text(
                "Cancellation rejected; expected /cancel_signal signal_id."
            )

    async def error_handler(update: Any, context: Any) -> None:
        del update
        logger.error("Telegram update failed: %s", context.error)

    application.add_handler(command_handler("start", command_start))
    application.add_handler(command_handler("help", command_help))
    application.add_handler(command_handler("status", command_status))
    application.add_handler(command_handler("chatid", command_chat_id))
    application.add_handler(command_handler("report_close", close_details))
    application.add_handler(command_handler("position", position_details))
    application.add_handler(command_handler("cancel_signal", cancel_signal))
    application.add_handler(callback_query_handler(callback_query, pattern=r"^signal:"))
    application.add_error_handler(error_handler)
    return application


def run_telegram_polling(
    token: str,
    callback_handler: CallbackHandler,
    *,
    authorization: TelegramAuthorization | None = None,
    status_provider: TelegramStatusProvider | None = None,
) -> None:
    """Run the Telegram polling service until interrupted by the process supervisor."""
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    application = create_telegram_application(
        token,
        callback_handler,
        authorization=authorization,
        status_provider=status_provider,
    )
    application.run_polling(allowed_updates=["message", "callback_query"])


async def _authorize_update(update: Any, authorization: TelegramAuthorization) -> bool:
    """Reply explicitly when a command is sent by an unauthorized user."""
    user_id = await _authorized_user_id(update, authorization)
    return user_id is not None


async def _authorized_user_id(
    update: Any, authorization: TelegramAuthorization
) -> int | None:
    user = update.effective_user
    if user is None or update.message is None:
        return None
    try:
        authorization.require_authorized(user.id)
    except PermissionError:
        await update.message.reply_text("Unauthorized user.")
        return None
    return int(user.id)


def _authorization_from_handler(
    callback_handler: CallbackHandler,
) -> TelegramAuthorization:
    """Use the callback handler's authorization when no separate one is supplied."""
    authorization = getattr(callback_handler, "_authorization", None)
    if not isinstance(authorization, TelegramAuthorization):
        raise ValueError("authorization is required for Telegram commands")
    return authorization
