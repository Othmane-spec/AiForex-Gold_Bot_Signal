"""Persistence bridge for conservative simulated signal outcomes."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models.entities import (
    MarketCandle,
    PerformanceTrade,
    Signal,
    TradeExit,
)
from app.performance.outcome_engine import (
    OutcomeCandle,
    OutcomeSignal,
    evaluate_simulated_signal,
)


def simulation_pnl_usd(realized_r: Decimal | None) -> Decimal | None:
    if realized_r is None:
        return None
    settings = get_settings()
    risk_usd = settings.simulation_capital_usd * settings.simulation_risk_fraction
    return realized_r * risk_usd


def evaluate_expired_signals(session: Session, *, now: datetime | None = None) -> int:
    """Persist simulations for all validated signals that have complete price levels."""
    _ = now  # kept for signature compatibility

    # Purge any historical simulated trades belonging to rejected signals
    rejected_sim_trade_ids = session.scalars(
        select(PerformanceTrade.id)
        .join(Signal, Signal.id == PerformanceTrade.signal_id)
        .where(
            Signal.status == "REJECTED",
            PerformanceTrade.source == "SIMULATED",
        )
    ).all()
    if rejected_sim_trade_ids:
        session.execute(
            delete(TradeExit).where(
                TradeExit.performance_trade_id.in_(rejected_sim_trade_ids)
            )
        )
        session.execute(
            delete(PerformanceTrade).where(
                PerformanceTrade.id.in_(rejected_sim_trade_ids)
            )
        )
        session.flush()

    signals = session.scalars(
        select(Signal)
        .where(
            Signal.stop_loss.is_not(None),
            Signal.status != "REJECTED",
        )
        .order_by(Signal.generated_at.asc())
    ).all()
    created = 0
    for signal in signals:
        existing = session.scalar(
            select(PerformanceTrade).where(
                PerformanceTrade.signal_id == signal.id,
                PerformanceTrade.source == "SIMULATED",
            )
        )
        if existing is not None and existing.status in ("CLOSED", "EXPIRED"):
            continue

        candles = session.scalars(
            select(MarketCandle)
            .where(
                MarketCandle.symbol_id == signal.symbol_id,
                MarketCandle.timeframe == signal.timeframe,
                MarketCandle.open_time >= signal.generated_at,
                MarketCandle.is_complete.is_(True),
            )
            .order_by(MarketCandle.open_time.asc())
        ).all()
        if not candles:
            continue

        entry = signal.entry_max if signal.direction == "BUY" else signal.entry_min
        risk = abs(entry - signal.stop_loss)
        if risk <= 0:
            continue

        tp1 = signal.take_profit_1 or (
            entry + risk if signal.direction == "BUY" else entry - risk
        )
        tp2 = (
            signal.take_profit_2
            or signal.take_profit
            or (entry + 2 * risk if signal.direction == "BUY" else entry - 2 * risk)
        )
        tp3 = signal.take_profit_3 or (
            entry + 3 * risk if signal.direction == "BUY" else entry - 3 * risk
        )

        if signal.direction not in {"BUY", "SELL"}:
            continue
        direction_lit: Literal["BUY", "SELL"] = (
            "BUY" if signal.direction == "BUY" else "SELL"
        )
        metadata = signal.performance_metadata or {}
        outcome = evaluate_simulated_signal(
            OutcomeSignal(
                direction=direction_lit,
                entry=entry,
                stop_loss=signal.stop_loss,
                take_profit_1=tp1,
                take_profit_2=tp2,
                take_profit_3=tp3,
                generated_at=signal.generated_at,
                expires_at=signal.expires_at,
            ),
            [OutcomeCandle(c.open_time, c.high, c.low) for c in candles],
        )

        monetary_pnl = simulation_pnl_usd(outcome.realized_r)
        trade_meta = {
            "reason": outcome.reason,
            "levels": metadata,
            "mfe": str(outcome.mfe),
            "mae": str(outcome.mae),
            "mfe_r": str(outcome.mfe_r),
            "mae_r": str(outcome.mae_r),
            "bars_held": outcome.bars_held,
            "reversal_after_tp1": outcome.reversal_after_tp1,
        }

        if existing is not None:
            existing.status = outcome.status
            existing.outcome = outcome.outcome
            existing.entry_price = outcome.entry_price
            existing.realized_r = outcome.realized_r
            existing.realized_pnl = monetary_pnl
            existing.opened_at = outcome.opened_at
            existing.closed_at = outcome.closed_at
            existing.performance_metadata = trade_meta
            # Bulk-delete old exits first (reliable with PostgreSQL unique constraints)
            session.execute(
                delete(TradeExit).where(TradeExit.performance_trade_id == existing.id)
            )
            session.flush()
            session.add_all(
                [
                    TradeExit(
                        performance_trade_id=existing.id,
                        target=exit_event.target,
                        price=exit_event.price,
                        allocation=exit_event.allocation,
                        realized_r=exit_event.realized_r,
                        occurred_at=exit_event.occurred_at,
                        source="SIMULATED",
                    )
                    for exit_event in outcome.exits
                ]
            )
            created += 1
        else:
            record = PerformanceTrade(
                signal_id=signal.id,
                source="SIMULATED",
                status=outcome.status,
                outcome=outcome.outcome,
                entry_price=outcome.entry_price,
                realized_pnl=monetary_pnl,
                realized_r=outcome.realized_r,
                opened_at=outcome.opened_at,
                closed_at=outcome.closed_at,
                performance_metadata=trade_meta,
            )
            session.add(record)
            session.flush()
            session.add_all(
                [
                    TradeExit(
                        performance_trade_id=record.id,
                        target=exit_event.target,
                        price=exit_event.price,
                        allocation=exit_event.allocation,
                        realized_r=exit_event.realized_r,
                        occurred_at=exit_event.occurred_at,
                        source="SIMULATED",
                    )
                    for exit_event in outcome.exits
                ]
            )
            created += 1
    session.commit()
    return created
