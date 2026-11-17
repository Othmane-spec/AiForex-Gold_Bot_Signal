"""Signal stores for tests and SQLAlchemy persistence."""

from datetime import UTC
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import (
    PerformanceTrade,
    Signal,
    TradeOutcome,
    UserExecution,
)
from app.signals.state import (
    ExecutionRecord,
    OutcomeRecord,
    SignalRecord,
    SignalStatus,
)


class SqlAlchemySignalStore:
    """Persist lifecycle status through an existing SQLAlchemy transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, signal_id: UUID) -> SignalRecord:
        """Load the signal status and expiration."""
        model = self._session.get(Signal, signal_id, with_for_update=True)
        if model is None:
            raise KeyError(f"signal not found: {signal_id}")
        execution = self._session.scalar(
            select(UserExecution)
            .where(UserExecution.signal_id == signal_id)
            .order_by(UserExecution.id)
            .limit(1)
        )
        outcome = (
            self._session.scalar(
                select(TradeOutcome).where(TradeOutcome.execution_id == execution.id)
            )
            if execution is not None
            else None
        )
        return SignalRecord(
            signal_id=model.id,
            status=SignalStatus(model.status),
            expires_at=model.expires_at.astimezone(UTC),
            execution=(
                ExecutionRecord(
                    actor_id=execution.actor_id,
                    confirmed_at=execution.executed_at or model.generated_at,
                    entry_price=execution.entry_price,
                    volume=execution.volume,
                    broker_ticket=execution.broker_ticket,
                )
                if execution is not None
                else None
            ),
            outcome=(
                OutcomeRecord(
                    actor_id=outcome.actor_id,
                    closed_at=outcome.closed_at,
                    label=outcome.label,
                    exit_price=outcome.exit_price,
                    pnl=outcome.pnl,
                    r_multiple=outcome.r_multiple,
                )
                if outcome is not None and execution is not None
                else None
            ),
        )

    def save(self, record: SignalRecord) -> None:
        """Persist lifecycle, execution, and outcome atomically."""
        model = self._session.get(Signal, record.signal_id)
        if model is None:
            raise KeyError(f"signal not found: {record.signal_id}")
        model.status = record.status.value
        execution = self._session.scalar(
            select(UserExecution)
            .where(UserExecution.signal_id == record.signal_id)
            .order_by(UserExecution.id)
            .limit(1)
        )
        if record.execution is not None:
            if execution is None:
                execution = UserExecution(
                    signal_id=record.signal_id,
                    actor_id=record.execution.actor_id,
                    status="EXECUTED",
                    volume=record.execution.volume,
                    entry_price=record.execution.entry_price,
                    broker_ticket=record.execution.broker_ticket,
                    executed_at=record.execution.confirmed_at,
                    execution_metadata={},
                )
                self._session.add(execution)
                self._session.flush()
            else:
                execution.actor_id = record.execution.actor_id
                execution.volume = record.execution.volume
                execution.entry_price = record.execution.entry_price
                execution.broker_ticket = record.execution.broker_ticket
                execution.executed_at = record.execution.confirmed_at
        performance_trade = self._session.scalar(
            select(PerformanceTrade).where(
                PerformanceTrade.signal_id == record.signal_id,
                PerformanceTrade.source == "ACTUAL",
            )
        )
        if record.execution is not None and performance_trade is None:
            performance_trade = PerformanceTrade(
                signal_id=record.signal_id,
                execution_id=execution.id if execution is not None else None,
                source="ACTUAL",
                status="OPEN",
                outcome="OPEN",
                entry_price=record.execution.entry_price,
                opened_at=record.execution.confirmed_at,
                performance_metadata={},
            )
            self._session.add(performance_trade)
            self._session.flush()
        elif performance_trade is not None and execution is not None:
            performance_trade.execution_id = execution.id
            performance_trade.entry_price = execution.entry_price
            performance_trade.opened_at = execution.executed_at
        if record.outcome is not None:
            if execution is None:
                raise ValueError("an outcome requires a recorded execution")
            outcome = self._session.scalar(
                select(TradeOutcome).where(TradeOutcome.execution_id == execution.id)
            )
            if outcome is None:
                self._session.add(
                    TradeOutcome(
                        execution_id=execution.id,
                        actor_id=record.outcome.actor_id,
                        label=record.outcome.label,
                        exit_price=record.outcome.exit_price,
                        pnl=record.outcome.pnl,
                        r_multiple=record.outcome.r_multiple,
                        closed_at=record.outcome.closed_at,
                    )
                )
            else:
                outcome.actor_id = record.outcome.actor_id
                outcome.label = record.outcome.label
                outcome.exit_price = record.outcome.exit_price
                outcome.pnl = record.outcome.pnl
                outcome.r_multiple = record.outcome.r_multiple
                outcome.closed_at = record.outcome.closed_at
            if performance_trade is None:
                raise ValueError("an outcome requires a performance trade")
            performance_trade.status = "CLOSED"
            performance_trade.outcome = record.outcome.label.upper()
            performance_trade.realized_pnl = record.outcome.pnl
            performance_trade.realized_r = record.outcome.r_multiple
            performance_trade.closed_at = record.outcome.closed_at
