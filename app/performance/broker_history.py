"""Pure, account-scoped MT5 deal reconciliation. No broker mutations."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

VERSION = "broker-v3"
ZERO = Decimal("0")
PRECISION = Decimal("0.0000000001")


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def account_key(server: str, login: str) -> str:
    """Pseudonymous account scope; raw login is not persisted."""
    if not server.strip() or not login.isdigit() or int(login) <= 0:
        raise ValueError("invalid MT5 account")
    return hashlib.sha256(
        json.dumps([server.strip().casefold(), str(int(login))]).encode()
    ).hexdigest()


def position_key(account: str, position: str) -> str:
    if len(account) != 64 or any(c not in "0123456789abcdef" for c in account):
        raise ValueError("invalid account key")
    if not position.isdigit() or int(position) <= 0 or str(int(position)) != position:
        raise ValueError("invalid position identifier")
    # Fits legacy unique broker_ticket columns, never interpreted as a raw ticket.
    return "mt5:" + hashlib.sha256(f"{account}:{position}".encode()).hexdigest()[:60]


@dataclass(frozen=True, slots=True)
class BrokerClaim:
    account_key: str
    position_id: str
    opened_at: datetime  # actual reported opening, UTC with seconds
    entry_price: Decimal
    volume: Decimal
    initial_risk: Decimal  # explicitly declared original monetary risk
    currency: str

    def validate(self) -> None:
        position_key(self.account_key, self.position_id)
        if self.opened_at.tzinfo is None:
            raise ValueError("opening time must include timezone")
        if any(
            not x.is_finite() or x <= ZERO
            for x in (self.entry_price, self.volume, self.initial_risk)
        ):
            raise ValueError("price, volume and initial monetary risk must be positive")
        if (
            len(self.currency) != 3
            or not self.currency.isalpha()
            or self.currency != self.currency.upper()
        ):
            raise ValueError("invalid account currency")

    def to_json(self) -> dict[str, str]:
        return {
            "account_key": self.account_key,
            "position_id": self.position_id,
            "opened_at": utc(self.opened_at).isoformat(),
            "entry_price": str(self.entry_price),
            "volume": str(self.volume),
            "initial_risk": str(self.initial_risk),
            "currency": self.currency,
            "risk_source": "USER_DECLARED_INITIAL_MONETARY_RISK",
        }

    @classmethod
    def from_json(cls, data: dict[str, str]) -> "BrokerClaim":
        claim = cls(
            data["account_key"],
            data["position_id"],
            datetime.fromisoformat(data["opened_at"]),
            Decimal(data["entry_price"]),
            Decimal(data["volume"]),
            Decimal(data["initial_risk"]),
            data["currency"],
        )
        claim.validate()
        return claim


@dataclass(frozen=True, slots=True)
class BrokerDeal:
    ticket: str
    order: str
    position_id: str
    symbol: str
    direction: str  # BUY or SELL
    entry: str  # IN, OUT, OUT_BY, INOUT, OTHER
    occurred_at: datetime
    volume: Decimal
    price: Decimal
    profit: Decimal
    commission: Decimal
    swap: Decimal
    fee: Decimal
    raw_time_msc: int | None = None

    @property
    def net(self) -> Decimal:
        return self.profit + self.commission + self.swap + self.fee

    def to_json(self) -> dict[str, str | int | None]:
        return {
            "ticket": self.ticket,
            "order": self.order,
            "position_id": self.position_id,
            "symbol": self.symbol,
            "direction": self.direction,
            "entry": self.entry,
            "occurred_at": utc(self.occurred_at).isoformat(),
            "volume": str(self.volume),
            "price": str(self.price),
            "profit": str(self.profit),
            "commission": str(self.commission),
            "swap": str(self.swap),
            "fee": str(self.fee),
            "net": str(self.net),
            "raw_time_msc": self.raw_time_msc,
        }


@dataclass(frozen=True, slots=True)
class PositionEvidence:
    account_key: str
    currency: str
    demo: bool
    position_id: str
    deals: tuple[BrokerDeal, ...]
    live_volume: Decimal  # zero only after successful open-position query
    live_direction: str | None
    live_symbol: str | None
    observed_at: datetime
    clock_proof: str  # explicitly qualified time-domain/capture reference
    full_history: bool = True


@dataclass(frozen=True, slots=True)
class DealClock:
    """Qualified account-specific fixed offset for a bounded UTC interval."""

    account_key: str
    offset_hours: int
    valid_from: datetime
    valid_until: datetime
    proof: str

    def normalize(self, raw_msc: int) -> datetime:
        if (
            not -12 <= self.offset_hours <= 14
            or not self.proof.strip()
            or self.valid_from.tzinfo is None
            or self.valid_until.tzinfo is None
        ):
            raise UnmatchedPosition("invalid deal clock qualification")
        converted = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(
            milliseconds=raw_msc, hours=-self.offset_hours
        )
        if not utc(self.valid_from) <= converted < utc(self.valid_until):
            raise UnmatchedPosition("deal falls outside qualified clock interval")
        return converted


@dataclass(frozen=True, slots=True)
class MatchedPosition:
    status: str
    opened_at: datetime
    closed_at: datetime | None
    entry_price: Decimal
    exit_price: Decimal | None
    volume: Decimal
    remaining: Decimal
    net_pnl: Decimal
    realized_r: Decimal
    deals: tuple[BrokerDeal, ...]


class UnmatchedPosition(ValueError):
    """Evidence cannot certify ownership or the position's lifecycle."""


def reconcile_position(
    claim: BrokerClaim,
    evidence: PositionEvidence,
    *,
    symbol: str,
    direction: str,
    signal_generated_at: datetime,
    signal_expires_at: datetime,
) -> MatchedPosition:
    """Match one entire position to one declared execution.

    Exact account/position/symbol/side/volume, price at 1e-10 numeric
    precision and opening UTC within one second (second-resolution reports).
    Reversals, reopened IDs, post-exit additions and missing history fail closed.
    """
    claim.validate()
    if not evidence.full_history or not evidence.clock_proof.strip():
        raise UnmatchedPosition("history or deal clock not qualified")
    if (claim.account_key, claim.position_id, claim.currency) != (
        evidence.account_key,
        evidence.position_id,
        evidence.currency,
    ):
        raise UnmatchedPosition("account, currency or position mismatch")
    if not evidence.deals:
        raise UnmatchedPosition("no deals for claimed position")
    if direction not in {"BUY", "SELL"}:
        raise UnmatchedPosition("invalid signal direction")
    if not evidence.live_volume.is_finite() or evidence.live_volume < ZERO:
        raise UnmatchedPosition("invalid live volume")
    deals = tuple(sorted(evidence.deals, key=lambda d: (utc(d.occurred_at), d.ticket)))
    if len({d.ticket for d in deals}) != len(deals):
        raise UnmatchedPosition("duplicate deal ticket")
    total_in = total_out = remaining = entry_value = exit_value = ZERO
    seen_exit = False
    previous: BrokerDeal | None = None
    for d in deals:
        if (
            not d.ticket.isdigit()
            or int(d.ticket) <= 0
            or not d.order.isdigit()
            or int(d.order) <= 0
        ):
            raise UnmatchedPosition("invalid deal/order ticket")
        if not (d.symbol == symbol and d.position_id == claim.position_id):
            raise UnmatchedPosition("position or broker symbol mismatch")
        if any(
            not v.is_finite()
            for v in (d.volume, d.price, d.profit, d.commission, d.swap, d.fee)
        ):
            raise UnmatchedPosition("invalid monetary/deal value")
        if (
            d.volume <= ZERO
            or d.price <= ZERO
            or utc(d.occurred_at) > utc(evidence.observed_at)
        ):
            raise UnmatchedPosition("invalid size, price or future deal")
        if (
            previous is not None
            and utc(previous.occurred_at) == utc(d.occurred_at)
            and (previous.entry == "IN") != (d.entry == "IN")
        ):
            raise UnmatchedPosition("same-time entry/exit order unclear")
        previous = d
        if d.entry == "IN":
            if seen_exit or d.direction != direction:
                raise UnmatchedPosition("scale-in/reopened/reversed position")
            if (
                not utc(signal_generated_at)
                <= utc(d.occurred_at)
                < utc(signal_expires_at)
            ):
                raise UnmatchedPosition("entry outside original signal window")
            total_in += d.volume
            remaining += d.volume
            entry_value += d.price * d.volume
        elif d.entry in {"OUT", "OUT_BY"}:
            seen_exit = True
            if d.direction != ("SELL" if direction == "BUY" else "BUY"):
                raise UnmatchedPosition("exit direction mismatch")
            if d.volume > remaining:
                raise UnmatchedPosition(
                    "exit exceeds known entries (truncated history)"
                )
            remaining -= d.volume
            total_out += d.volume
            exit_value += d.price * d.volume
        else:
            raise UnmatchedPosition("reversal, cancelled or unattributed deal")
    if total_in != claim.volume:
        raise UnmatchedPosition("claimed volume differs from full entry volume")
    opened = utc(deals[0].occurred_at)
    if abs(opened - utc(claim.opened_at)) > timedelta(seconds=1):
        raise UnmatchedPosition("claimed opening time does not match broker")
    avg = entry_value / total_in
    if avg.quantize(PRECISION) != claim.entry_price.quantize(PRECISION):
        raise UnmatchedPosition("claimed entry price differs from broker VWAP")
    if remaining != evidence.live_volume:
        raise UnmatchedPosition("live position/ledger residual mismatch")
    if remaining > ZERO and (evidence.live_symbol, evidence.live_direction) != (
        symbol,
        direction,
    ):
        raise UnmatchedPosition("live position symbol/direction mismatch")
    if remaining == ZERO and (
        evidence.live_symbol is not None or evidence.live_direction is not None
    ):
        raise UnmatchedPosition("zero volume with inconsistent live position")
    net = sum((d.net for d in deals), ZERO)
    return MatchedPosition(
        "CLOSED" if remaining == ZERO else "OPEN",
        opened,
        utc(deals[-1].occurred_at) if remaining == ZERO else None,
        avg.quantize(PRECISION),
        (exit_value / total_out).quantize(PRECISION) if total_out else None,
        total_in,
        remaining,
        net.quantize(PRECISION),
        (net / claim.initial_risk).quantize(PRECISION),
        deals,
    )
