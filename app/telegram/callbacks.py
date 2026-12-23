"""Authorized Telegram callback parsing and lifecycle delegation."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Protocol
from uuid import UUID

from app.performance.broker_history import BrokerClaim
from app.telegram.authorization import TelegramAuthorization


class SignalLifecycle(Protocol):
    """Phase-11 lifecycle operations used by Telegram callbacks."""

    def accept(self, signal_id: UUID, actor_id: str) -> None:
        """Record signal acceptance."""

    def reject(self, signal_id: UUID, actor_id: str) -> None:
        """Record signal rejection."""

    def confirm_execution(self, signal_id: UUID, actor_id: str) -> None:
        """Record manual execution confirmation."""

    def cancel(self, signal_id: UUID, actor_id: str) -> None:
        """Cancel an unexecuted signal."""

    def bind_execution(
        self, signal_id: UUID, actor_id: str, claim: BrokerClaim
    ) -> None:
        """Record a declared broker position scope."""

    def report_closed(
        self,
        signal_id: UUID,
        actor_id: str,
        exit_price: Decimal,
        pnl: Decimal,
        r_multiple: Decimal,
        label: str,
    ) -> None:
        """Record a manual closure report with complete outcome data."""


@dataclass(frozen=True, slots=True)
class CallbackResult:
    """Explicit callback handling outcome."""

    accepted: bool
    action: str | None
    reason: str
    signal_id: UUID | None = None


class CallbackHandler:
    """Authorize, parse, and delegate callbacks with no silent fallback."""

    _actions = {
        "accept": "accept",
        "reject": "reject",
        "cancel": "cancel",
        "confirm_execution": "confirm_execution",
        "report_closed": "report_closed",
    }

    def __init__(
        self,
        authorization: TelegramAuthorization,
        lifecycle: SignalLifecycle,
    ) -> None:
        self._authorization = authorization
        self._lifecycle = lifecycle

    def handle(self, user_id: int, callback_data: str) -> CallbackResult:
        """Handle one callback and return a user-safe result."""
        try:
            self._authorization.require_authorized(user_id)
            prefix, raw_signal_id, raw_action = callback_data.split(":")
            signal_id = UUID(raw_signal_id)
            action = self._actions[raw_action]
        except PermissionError:
            return CallbackResult(False, None, "unauthorized user")
        except (KeyError, ValueError):
            return CallbackResult(False, None, "invalid callback")
        if prefix != "signal":
            return CallbackResult(False, None, "invalid callback")

        if action == "report_closed":
            return CallbackResult(
                True,
                action,
                "closure details required",
                signal_id,
            )
        operation = getattr(self._lifecycle, action)
        operation(signal_id, str(user_id))
        return CallbackResult(True, action, "callback recorded", signal_id)

    def complete_close(
        self,
        user_id: int,
        signal_id: UUID,
        exit_price: Decimal,
        pnl: Decimal,
        r_multiple: Decimal,
        label: str,
    ) -> None:
        """Authorize and persist a complete closure report."""
        self._authorization.require_authorized(user_id)
        self._lifecycle.report_closed(
            signal_id,
            str(user_id),
            exit_price,
            pnl,
            r_multiple,
            label,
        )

    def complete_position(
        self, user_id: int, signal_id: UUID, claim: BrokerClaim
    ) -> None:
        self._authorization.require_authorized(user_id)
        self._lifecycle.bind_execution(signal_id, str(user_id), claim)


def parse_position_details(text: str) -> tuple[UUID, BrokerClaim]:
    """Parse an explicit, restart-safe position declaration."""
    parts = text.split()
    if len(parts) != 8:
        raise ValueError(
            "expected signal_id account_key position_id opened_utc "
            "entry volume risk currency"
        )
    try:
        claim = BrokerClaim(
            parts[1],
            parts[2],
            datetime.fromisoformat(parts[3]),
            Decimal(parts[4]),
            Decimal(parts[5]),
            Decimal(parts[6]),
            parts[7].upper(),
        )
        claim.validate()
        return UUID(parts[0]), claim
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("invalid broker position declaration") from exc


def parse_close_details(text: str) -> tuple[Decimal, Decimal, Decimal, str]:
    """Parse ``exit_price pnl r_multiple label`` from a Telegram message."""
    parts = text.strip().split(maxsplit=3)
    if len(parts) != 4 or not parts[3].strip():
        raise ValueError("expected: exit_price pnl r_multiple label")
    try:
        exit_price, pnl, r_multiple = (
            Decimal(parts[0]),
            Decimal(parts[1]),
            Decimal(parts[2]),
        )
    except InvalidOperation as exc:
        raise ValueError(
            "exit_price, pnl, and r_multiple must be decimal numbers"
        ) from exc
    if not all(value.is_finite() for value in (exit_price, pnl, r_multiple)):
        raise ValueError("close values must be finite")
    if exit_price <= 0:
        raise ValueError("exit_price must be positive")
    return exit_price, pnl, r_multiple, parts[3].strip()
