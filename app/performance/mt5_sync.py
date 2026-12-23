"""Account-scoped reconciliation of declared manual executions (read only at MT5)."""

from datetime import UTC, datetime
from decimal import InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database.models.entities import (
    PerformanceTrade,
    Signal,
    Symbol,
    TradeOutcome,
    UserExecution,
)
from app.market_data.errors import MT5ConnectionError
from app.market_data.mt5_connector import MT5Gateway
from app.performance.broker_history import (
    VERSION,
    BrokerClaim,
    DealClock,
    UnmatchedPosition,
    position_key,
    reconcile_position,
    utc,
)


def configured_deal_clock(settings: Settings) -> DealClock | None:
    key, offset, start, end, proof = (
        settings.mt5_deal_clock_account_key,
        settings.mt5_deal_clock_offset_hours,
        settings.mt5_deal_clock_valid_from,
        settings.mt5_deal_clock_valid_until,
        settings.mt5_deal_clock_proof,
    )
    if key is None or offset is None or start is None or end is None or proof is None:
        return None
    if (
        start.tzinfo is None
        or end.tzinfo is None
        or utc(start) >= utc(end)
        or not proof.strip()
    ):
        raise ValueError("invalid MT5 deal clock qualification")
    position_key(key, "1")
    return DealClock(key, offset, start, end, proof)


def sync_closed_mt5_trades(
    session: Session,
    gateway: MT5Gateway,
    *,
    now: datetime | None = None,
) -> int:
    """Reconcile only bound v3 declarations. Caller owns the transaction.

    Legacy confirmations are never auto-matched by symbol, direction or date.
    The durable ledger lives in ACTUAL metadata with one record per raw deal;
    no synthetic TP labels are written into the simulation-oriented trade_exits.
    """
    current = utc(now or datetime.now(UTC))
    rows = session.execute(
        select(UserExecution, Signal, Symbol)
        .join(Signal, Signal.id == UserExecution.signal_id)
        .join(Symbol, Symbol.id == Signal.symbol_id)
        .order_by(Signal.id, UserExecution.id)
        .with_for_update(of=Signal)
    ).all()
    claimed: dict[str, list[object]] = {}
    for execution, _, _ in rows:
        meta = execution.execution_metadata or {}
        if meta.get("execution_version") != VERSION or not meta.get("claim"):
            continue
        try:
            claim = BrokerClaim.from_json(meta["claim"])
            key = position_key(claim.account_key, claim.position_id)
            claimed.setdefault(key, []).append(execution.id)
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
    changed = 0
    for execution, signal, symbol in rows:
        meta = execution.execution_metadata or {}
        if meta.get("execution_version") != VERSION or not meta.get("claim"):
            continue
        if execution.status == "MATCHED_CLOSED":
            continue
        trade = session.scalar(
            select(PerformanceTrade).where(
                PerformanceTrade.signal_id == signal.id,
                PerformanceTrade.source == "ACTUAL",
            )
        )
        # A legacy trade must never be changed by the new automated importer.
        if (
            trade is None
            or (trade.performance_metadata or {}).get("reconciliation_version")
            != VERSION
        ):
            continue
        if trade.execution_id != execution.id or signal.status not in {
            "EXECUTION_CONFIRMED",
            "CLOSE_REPORTED",
        }:
            continue
        old = trade.performance_metadata or {}
        try:
            claim = BrokerClaim.from_json(meta["claim"])
            key = position_key(claim.account_key, claim.position_id)
            if claimed.get(key) != [execution.id] or execution.broker_ticket != key:
                raise UnmatchedPosition("duplicate or unreserved scoped position")
            raw = gateway.get_position_evidence(claim.account_key, claim.position_id)
            result = reconcile_position(
                claim,
                raw,
                symbol=symbol.broker_symbol,
                direction=signal.direction,
                signal_generated_at=signal.generated_at,
                signal_expires_at=signal.expires_at,
            )
            if any(utc(d.occurred_at) > current for d in result.deals):
                raise UnmatchedPosition("deal after synchronization cutoff")
            ledger = [d.to_json() for d in result.deals]
            previous = old.get("deals", [])
            if ledger[: len(previous)] != previous:
                raise UnmatchedPosition("previous verified deal history changed")
            if (
                result.status == "CLOSED"
                and session.scalar(
                    select(TradeOutcome.id).where(
                        TradeOutcome.execution_id == execution.id
                    )
                )
                is not None
            ):
                raise UnmatchedPosition("pre-existing outcome requires manual review")
            if (
                session.scalar(
                    select(PerformanceTrade.id).where(
                        PerformanceTrade.broker_ticket == key,
                        PerformanceTrade.id != trade.id,
                    )
                )
                is not None
            ):
                raise UnmatchedPosition("scoped position already assigned")
        except (
            MT5ConnectionError,
            UnmatchedPosition,
            ValueError,
            TypeError,
            KeyError,
            InvalidOperation,
            AttributeError,
        ) as exc:
            # Keep any last verified snapshot; do not silently assert current
            # opening, closure, or PnL when a read fails.
            reason = (
                str(exc)
                if isinstance(exc, (MT5ConnectionError, UnmatchedPosition))
                else "invalid or unavailable broker evidence"
            )
            if old.get("match_status") != "UNMATCHED" or old.get("reason") != reason:
                trade.performance_metadata = {
                    **old,
                    "match_status": "UNMATCHED",
                    "reason": reason,
                }
                trade.status = trade.outcome = "UNMATCHED"
                trade.realized_pnl = trade.realized_r = None
                trade.closed_at = None
                execution.status = "UNMATCHED"
                changed += 1
            continue
        label = (
            (
                "WIN"
                if result.net_pnl > 0
                else "LOSS"
                if result.net_pnl < 0
                else "BREAK_EVEN"
            )
            if result.status == "CLOSED"
            else "OPEN"
        )
        new_meta = {
            **old,
            "reconciliation_version": VERSION,
            "match_status": "MATCHED",
            "account_key": claim.account_key,
            "currency": raw.currency,
            "demo": raw.demo,
            "position_id": claim.position_id,
            "initial_risk": str(claim.initial_risk),
            "risk_source": "USER_DECLARED_INITIAL_MONETARY_RISK",
            "clock_proof": raw.clock_proof,
            "deals": ledger,
            "entry_volume": str(result.volume),
            "remaining_volume": str(result.remaining),
            "exit_vwap": str(result.exit_price)
            if result.exit_price is not None
            else None,
            "broker_net_pnl": str(result.net_pnl),
            "reason": "full position ledger and live-residual corroborated",
        }
        if trade.status == result.status and old == new_meta:
            continue
        trade.broker_ticket = key
        trade.status, trade.outcome = result.status, label
        trade.entry_price = result.entry_price
        trade.realized_pnl, trade.realized_r = result.net_pnl, result.realized_r
        trade.opened_at, trade.closed_at = result.opened_at, result.closed_at
        trade.performance_metadata = new_meta
        execution.status = (
            "MATCHED_CLOSED" if result.status == "CLOSED" else "MATCHED_OPEN"
        )
        execution.executed_at = result.opened_at
        execution.entry_price = result.entry_price
        execution.volume = result.volume
        if result.status == "CLOSED":
            assert result.closed_at is not None and result.exit_price is not None
            session.add(
                TradeOutcome(
                    execution_id=execution.id,
                    actor_id=execution.actor_id,
                    label=label,
                    exit_price=result.exit_price,
                    pnl=result.net_pnl,
                    r_multiple=result.realized_r,
                    closed_at=result.closed_at,
                    notes="MT5 full position ledger; R on declared initial risk.",
                )
            )
            signal.status = "CLOSED"
            signal_meta = signal.performance_metadata or {}
            events = list(signal_meta.get("lifecycle_events", []))
            events.append(
                {
                    "type": "BROKER_CLOSED",
                    "actor_id": "broker",
                    "at": current.isoformat(),
                    "position_key": key,
                }
            )
            signal.performance_metadata = {**signal_meta, "lifecycle_events": events}
        session.flush()
        changed += 1
    return changed
