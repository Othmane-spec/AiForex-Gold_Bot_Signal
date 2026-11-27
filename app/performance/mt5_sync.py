"""Reconcile Telegram-approved signals with closed MT5 positions."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import (
    PerformanceTrade,
    Signal,
    Symbol,
    TradeOutcome,
    UserExecution,
)
from app.market_data.mt5_connector import BrokerClosedTrade, MT5Gateway


def sync_closed_mt5_trades(
    session: Session,
    gateway: MT5Gateway,
    *,
    now: datetime | None = None,
) -> int:
    """Import only broker trades that can be matched to a Telegram execution."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    broker_trades = gateway.get_closed_trades(current - timedelta(days=30), current)
    imported = 0
    for broker_trade in broker_trades:
        if _already_imported(session, broker_trade):
            continue
        match = _match_execution(session, broker_trade)
        if match is None:
            continue
        execution, signal = match
        risk = abs((execution.entry_price or signal.entry_max) - signal.stop_loss)
        price_move = (
            broker_trade.exit_price - broker_trade.entry_price
            if signal.direction == "BUY"
            else broker_trade.entry_price - broker_trade.exit_price
        )
        realized_r = price_move / risk if risk > 0 else Decimal("0")
        label = (
            "WIN"
            if broker_trade.pnl > 0
            else "LOSS"
            if broker_trade.pnl < 0
            else "BREAK_EVEN"
        )
        trade = session.scalar(
            select(PerformanceTrade).where(
                PerformanceTrade.execution_id == execution.id,
                PerformanceTrade.source == "ACTUAL",
            )
        )
        if trade is None:
            trade = PerformanceTrade(
                signal_id=signal.id,
                execution_id=execution.id,
                broker_ticket=broker_trade.ticket,
                source="ACTUAL",
                status="CLOSED",
                outcome=label,
                entry_price=broker_trade.entry_price,
                realized_pnl=broker_trade.pnl,
                realized_r=realized_r,
                opened_at=execution.executed_at,
                closed_at=broker_trade.closed_at,
                performance_metadata={"position_id": broker_trade.position_id},
            )
            session.add(trade)
        else:
            trade.broker_ticket = broker_trade.ticket
            trade.status = "CLOSED"
            trade.outcome = label
            trade.realized_pnl = broker_trade.pnl
            trade.realized_r = realized_r
            trade.closed_at = broker_trade.closed_at
        execution.broker_ticket = broker_trade.ticket
        outcome = session.scalar(
            select(TradeOutcome).where(TradeOutcome.execution_id == execution.id)
        )
        if outcome is None:
            session.add(
                TradeOutcome(
                    execution_id=execution.id,
                    actor_id=execution.actor_id,
                    label=label,
                    exit_price=broker_trade.exit_price,
                    pnl=broker_trade.pnl,
                    r_multiple=realized_r,
                    closed_at=broker_trade.closed_at,
                    notes="Imported automatically from MT5 history.",
                )
            )
        signal.status = "CLOSED"
        imported += 1
    return imported


def _already_imported(session: Session, trade: BrokerClosedTrade) -> bool:
    return (
        session.scalar(
            select(PerformanceTrade.id).where(
                PerformanceTrade.broker_ticket == trade.ticket,
                PerformanceTrade.source == "ACTUAL",
            )
        )
        is not None
    )


def _match_execution(
    session: Session, trade: BrokerClosedTrade
) -> tuple[UserExecution, Signal] | None:
    rows = session.execute(
        select(UserExecution, Signal, Symbol)
        .join(Signal, Signal.id == UserExecution.signal_id)
        .join(Symbol, Symbol.id == Signal.symbol_id)
        .where(
            Symbol.canonical_name == "XAUUSD",
            Signal.direction == trade.direction,
            UserExecution.executed_at.is_not(None),
            UserExecution.executed_at <= trade.closed_at,
            UserExecution.executed_at >= trade.closed_at - timedelta(days=2),
        )
        .order_by(UserExecution.executed_at.desc())
    ).all()
    if len(rows) != 1:
        return None
    execution, signal, _ = rows[0]
    return execution, signal
