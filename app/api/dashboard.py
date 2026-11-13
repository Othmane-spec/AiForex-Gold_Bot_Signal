"""Authenticated, read-only dashboard API."""

from datetime import datetime
from decimal import Decimal
from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models.entities import RiskAssessment, Signal, Symbol
from app.database.session import create_session_factory

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


class DashboardSignal(BaseModel):
    """Public signal representation with no provider or account secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    timeframe: str
    direction: str
    status: str
    entry_min: Decimal
    entry_max: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_reward: Decimal
    confidence: Decimal | None
    risk_decision: str | None
    generated_at: datetime
    expires_at: datetime


class DashboardSignalPage(BaseModel):
    """Paginated dashboard signal response with total count."""

    items: list[DashboardSignal]
    total: int
    limit: int
    offset: int


def _require_dashboard_token(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Require the backend-configured dashboard token for every read."""
    configured = get_settings().dashboard_read_token
    expected = (
        f"Bearer {configured.get_secret_value()}" if configured is not None else ""
    )
    if configured is None or authorization is None or not compare_digest(
        authorization, expected
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="dashboard authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _dashboard_session() -> Session:
    """Create a session only after authentication has been evaluated."""
    return create_session_factory()()


@router.get(
    "/signals",
    response_model=DashboardSignalPage,
    dependencies=[Depends(_require_dashboard_token)],
)
def list_signals(
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    deduplicate: Annotated[bool, Query()] = True,
) -> DashboardSignalPage:
    """Return sanitized signals for the operational dashboard with optional deduplication."""
    session = _dashboard_session()
    try:
        base_query = (
            select(Signal, Symbol, RiskAssessment)
            .join(Symbol, Signal.symbol_id == Symbol.id)
            .outerjoin(RiskAssessment, RiskAssessment.signal_id == Signal.id)
        )
        if status_filter and status_filter.upper() != "ALL":
            base_query = base_query.where(Signal.status == status_filter.upper())

        base_query = base_query.order_by(Signal.generated_at.desc())

        if deduplicate:
            # Query recent signals and deduplicate repeating signals within same hour & price cluster
            all_rows = session.execute(base_query.limit(200)).all()
            deduped_rows = []
            seen_signatures: set[str] = set()

            for signal, symbol, risk in all_rows:
                round_entry = round(float(signal.entry_min), 1)
                time_bucket = signal.generated_at.strftime("%Y-%m-%d-%H")
                sig = f"{symbol.canonical_name}:{signal.direction}:{round_entry}:{time_bucket}"
                if sig in seen_signatures:
                    continue
                seen_signatures.add(sig)
                deduped_rows.append((signal, symbol, risk))

            total_count = len(deduped_rows)
            page_rows = deduped_rows[offset : offset + limit]
        else:
            count_stmt = select(func.count(Signal.id))
            if status_filter and status_filter.upper() != "ALL":
                count_stmt = count_stmt.where(Signal.status == status_filter.upper())
            total_count = session.scalar(count_stmt) or 0
            page_rows = session.execute(base_query.limit(limit).offset(offset)).all()

        items = [
            DashboardSignal(
                id=signal.id,
                symbol=symbol.canonical_name,
                timeframe=signal.timeframe,
                direction=signal.direction,
                status=signal.status,
                entry_min=signal.entry_min,
                entry_max=signal.entry_max,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                risk_reward=signal.risk_reward,
                confidence=signal.confidence,
                risk_decision=risk.decision if risk is not None else None,
                generated_at=signal.generated_at,
                expires_at=signal.expires_at,
            )
            for signal, symbol, risk in page_rows
        ]
        return DashboardSignalPage(
            items=items,
            total=total_count,
            limit=limit,
            offset=offset,
        )
    finally:
        session.close()
