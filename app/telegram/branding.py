"""Telegram visual branding service using configured project logo assets."""

import logging
from html import escape
from pathlib import Path
from typing import Any, Protocol, cast, runtime_checkable

logger = logging.getLogger(__name__)

# Telegram sendPhoto caption limit is 1024 characters.
TELEGRAM_PHOTO_CAPTION_LIMIT = 1024


@runtime_checkable
class BrandedTelegramSender(Protocol):
    """Extended sender protocol supporting photo + HTML caption."""

    def send_message(
        self, chat_id: int, text: str, buttons: tuple[str, ...]
    ) -> int | None: ...

    def send_photo(
        self,
        chat_id: int,
        photo_path: Path,
        caption: str,
        buttons: tuple[str, ...] = (),
    ) -> int | None: ...


class TelegramBrandingService:
    """Attach the configured project logo and consistent header to Telegram alerts."""

    def __init__(
        self,
        logo_path: str | Path | None = None,
        brand_name: str = "XAUUSD Gold Signal Engine",
    ) -> None:
        self._logo_path = Path(logo_path) if logo_path else None
        self._brand_name = brand_name

    @property
    def logo_available(self) -> bool:
        """Return True only when a configured logo file exists on disk."""
        return bool(self._logo_path and self._logo_path.is_file())

    @property
    def logo_path(self) -> Path | None:
        return self._logo_path

    def send_branded_message(
        self,
        sender: Any,
        chat_id: int,
        html_text: str,
        buttons: tuple[str, ...] = (),
        *,
        include_logo: bool = True,
        reply_to_message_id: int | None = None,
    ) -> int | None:
        """Send an HTML message, attaching the existing project logo when configured."""
        reply_kwargs: dict[str, Any] = (
            {"reply_to_message_id": reply_to_message_id}
            if reply_to_message_id is not None
            else {}
        )
        if (
            include_logo
            and self.logo_available
            and isinstance(sender, BrandedTelegramSender)
        ):
            assert self._logo_path is not None
            if len(html_text) <= TELEGRAM_PHOTO_CAPTION_LIMIT:
                return sender.send_photo(
                    chat_id, self._logo_path, html_text, buttons, **reply_kwargs
                )
            # Message exceeds photo caption limit: send branded logo banner first,
            # then the full formatted HTML message with inline buttons.
            banner_caption = f"🥇 <b>{escape(self._brand_name)}</b>"
            sender.send_photo(
                chat_id, self._logo_path, banner_caption, (), **reply_kwargs
            )
            return sender.send_message(chat_id, html_text, buttons, **reply_kwargs)

        return cast(
            int | None, sender.send_message(chat_id, html_text, buttons, **reply_kwargs)
        )
