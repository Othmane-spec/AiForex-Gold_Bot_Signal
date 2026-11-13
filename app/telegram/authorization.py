"""Telegram identity authorization."""


class TelegramAuthorization:
    """Allow actions only for explicitly configured user IDs."""

    def __init__(self, allowed_user_ids: set[int]) -> None:
        self._allowed_user_ids = frozenset(allowed_user_ids)

    def require_authorized(self, user_id: int) -> None:
        """Raise when a Telegram user is not authorized."""
        if user_id not in self._allowed_user_ids:
            raise PermissionError("Telegram user is not authorized")
