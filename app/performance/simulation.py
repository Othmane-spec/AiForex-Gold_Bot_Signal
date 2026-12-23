"""Persistence bridge for causal-v2 simulations, preserving all legacy rows."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models.entities import (
    MarketCandle,
    PerformanceTrade,
    Signal,
    Symbol,
    TradeExit,
)
from app.market_data.qualified_history import END, START, qualified_grid
from app.performance.outcome_engine import (
    PRECISION,
    VERSION,
    OutcomeCandle,
    OutcomeResult,
    evaluate_simulated_signal,
    utc,
)
from app.performance.trade_plan import read_plan

ELIGIBLE = (
    "VALIDATED",
    "SENT",
    "ACCEPTED",
    "EXECUTION_CONFIRMED",
    "CLOSE_REPORTED",
    "CLOSED",
    "EXPIRED",
)


def simulation_pnl_usd(realized_r: Decimal | None) -> Decimal | None:
    """Legacy display helper only. V2 freezes its own risk scale."""
    if realized_r is None:
        return None
    settings = get_settings()
    return (
        realized_r * settings.simulation_capital_usd * settings.simulation_risk_fraction
    )


def _entry_bar_floor(generated_at: datetime, timeframe: str) -> datetime:
    ts = utc(generated_at)
    if timeframe.upper() == "M15":
        return ts.replace(minute=ts.minute // 15 * 15, second=0, microsecond=0)
    if timeframe.upper() == "H1":
        return ts.replace(minute=0, second=0, microsecond=0)
    return ts.replace(second=0, microsecond=0)


def _preserve_tz(value: datetime, reference: datetime) -> datetime:
    return value.replace(tzinfo=None) if reference.tzinfo is None else value


def evaluate_expired_signals(session: Session, *, now: datetime | None = None) -> int:
    """Persist only versioned plans. Caller owns commit/rollback.

    Old trades, even rejected or open, remain untouched. Row locks serialize
    concurrent runs for the same signal on PostgreSQL.
    """
    current = utc(now or datetime.now(UTC))
    candidates = session.execute(
        select(Signal, Symbol.canonical_name)
        .join(Symbol, Symbol.id == Signal.symbol_id)
        .where(Signal.status.in_(ELIGIBLE), Signal.generated_at <= current)
        .order_by(Signal.id)
        .with_for_update(of=Signal)
    ).all()
    qualified = frozenset(qualified_grid("M15").to_pydatetime())

    def expected(t: datetime) -> bool:
        return t in qualified if START <= t < END else True

    changed = 0
    for signal, symbol in candidates:
        if symbol != "XAUUSD":
            continue
        metadata = signal.performance_metadata or {}
        raw_plan = metadata.get("simulation_plan")
        if not isinstance(raw_plan, dict) or raw_plan.get("version") != VERSION:
            continue
        existing = session.scalar(
            select(PerformanceTrade).where(
                PerformanceTrade.signal_id == signal.id,
                PerformanceTrade.source == "SIMULATED",
            )
        )
        if existing is not None:
            old = existing.performance_metadata or {}
            if old.get("engine_version") != VERSION or existing.status in (
                "CLOSED",
                "EXPIRED",
            ):
                continue
            if old.get("as_of") and utc(datetime.fromisoformat(old["as_of"])) > current:
                continue
        plan = None
        try:
            plan = read_plan(signal)
            floor = _entry_bar_floor(signal.generated_at, "M15")
            records = session.scalars(
                select(MarketCandle)
                .where(
                    MarketCandle.symbol_id == signal.symbol_id,
                    MarketCandle.timeframe == "M15",
                    MarketCandle.open_time >= _preserve_tz(floor, signal.generated_at),
                    MarketCandle.open_time <= current - timedelta(minutes=15),
                    MarketCandle.is_complete.is_(True),
                )
                .order_by(MarketCandle.open_time)
            ).all()
            outcome = evaluate_simulated_signal(
                plan.levels,
                [
                    OutcomeCandle(utc(c.open_time), c.high, c.low, c.open, c.close)
                    for c in records
                ],
                as_of=current,
                expected_open=expected,
                allocations=plan.allocations,
                breakeven_mode=plan.breakeven_mode,
                costs=plan.costs,
                trailing_after_tp2=plan.trailing_after_tp2,
            )
        except (ValueError, KeyError, TypeError, InvalidOperation) as exc:
            outcome = OutcomeResult(
                "DATA_UNAVAILABLE",
                "DATA_UNAVAILABLE",
                None,
                None,
                None,
                None,
                (),
                str(exc),
            )
        monetary = None
        ledger = []
        if plan is not None:
            for event in outcome.exits:
                ledger.append(
                    {
                        "target": event.target,
                        "gross_r": str(event.gross_r),
                        "cost_r": str(event.cost_r),
                        "net_r": str(event.realized_r),
                        "pnl_usd": str(
                            (event.realized_r * plan.risk_usd).quantize(PRECISION)
                        ),
                    }
                )
            if outcome.realized_r is not None:
                monetary = sum((Decimal(e["pnl_usd"]) for e in ledger), Decimal("0"))
        trade_meta = {
            "engine_version": VERSION,
            "reason": outcome.reason,
            "levels": metadata,
            "as_of": current.isoformat(),
            "pnl_source": "ESTIMATED_SWAP_UNKNOWN"
            if plan is None or plan.costs.swap_r_per_day is None
            else "ESTIMATED",
            "ledger": ledger,
            "excursions": "LOWER_BOUND",
            "mfe": str(outcome.mfe),
            "mae": str(outcome.mae),
            "mfe_r": str(outcome.mfe_r),
            "mae_r": str(outcome.mae_r),
            "bars_held": outcome.bars_held,
            "reversal_after_tp1": outcome.reversal_after_tp1,
        }
        if existing is None:
            existing = PerformanceTrade(signal_id=signal.id, source="SIMULATED")
            session.add(existing)
        else:
            # Compare the business state excluding the observation clock.
            previous = dict(existing.performance_metadata or {})
            previous.pop("as_of", None)
            comparable = dict(trade_meta)
            comparable.pop("as_of", None)
            if previous == comparable and existing.status == outcome.status:
                # Preserve exit IDs but advance the observation watermark.
                if existing.performance_metadata != trade_meta:
                    existing.performance_metadata = trade_meta
                    session.flush()
                continue
            session.execute(
                delete(TradeExit).where(TradeExit.performance_trade_id == existing.id)
            )
        existing.status = outcome.status
        existing.outcome = outcome.outcome
        existing.entry_price = outcome.entry_price
        existing.realized_r = outcome.realized_r
        existing.realized_pnl = monetary
        existing.opened_at = outcome.opened_at
        existing.closed_at = outcome.closed_at
        existing.performance_metadata = trade_meta
        session.flush()
        session.add_all(
            [
                TradeExit(
                    performance_trade_id=existing.id,
                    target=e.target,
                    price=e.price,
                    allocation=e.allocation,
                    realized_r=e.realized_r,
                    occurred_at=e.occurred_at,
                    source="SIMULATED",
                )
                for e in outcome.exits
            ]
        )
        session.flush()
        changed += 1
    return changed
