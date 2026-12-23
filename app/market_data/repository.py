"""Persistence boundary for validated market data."""

from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import MarketCandle, Symbol
from app.market_data.errors import DataValidationError
from app.market_data.types import Candle


class MarketDataRepository:
    """Persist validated candles using an existing transaction session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def store_candles(
        self,
        candles: Iterable[Candle],
        symbol_id: UUID,
        *,
        verify_snapshot: bool = False,
    ) -> int:
        """Add validated candles and return the number staged for commit."""
        candle_list = list(candles)
        if not candle_list:
            return 0
        timeframes = {c.timeframe for c in candle_list}

        def _norm_utc(dt: datetime) -> datetime:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt.astimezone(UTC).replace(microsecond=0)

        min_time = min(_norm_utc(c.open_time) for c in candle_list)
        max_time = max(_norm_utc(c.open_time) for c in candle_list)
        existing_candles = self._session.scalars(
            select(MarketCandle).where(
                MarketCandle.symbol_id == symbol_id,
                MarketCandle.timeframe.in_(timeframes),
                MarketCandle.open_time >= min_time,
                MarketCandle.open_time <= max_time,
            )
        ).all()

        existing = {(c.timeframe, _norm_utc(c.open_time)): c for c in existing_candles}
        if verify_snapshot:
            # A validated single-timeframe range must not contain extra stored bars.
            if len(timeframes) != 1:
                raise DataValidationError(
                    "snapshot verification requires one timeframe"
                )
            incoming = {(c.timeframe, _norm_utc(c.open_time)) for c in candle_list}
            extra = existing.keys() - incoming
            if extra:
                raise DataValidationError(
                    f"stored candle absent from broker snapshot: {min(extra)}; "
                    "historical reconciliation required"
                )
        seen = set(existing)
        models = []
        for candle in candle_list:
            key = (candle.timeframe, _norm_utc(candle.open_time))
            stored = existing.get(key)
            if stored is not None and (
                (
                    stored.open,
                    stored.high,
                    stored.low,
                    stored.close,
                    stored.tick_volume,
                    stored.is_complete,
                )
                != (
                    candle.open,
                    candle.high,
                    candle.low,
                    candle.close,
                    candle.tick_volume,
                    candle.is_complete,
                )
            ):
                raise DataValidationError(
                    f"stored candle differs from broker at {candle.symbol}/{key}; "
                    "historical reconciliation required"
                )
            if key not in seen:
                seen.add(key)
                models.append(
                    MarketCandle(
                        symbol_id=symbol_id,
                        timeframe=candle.timeframe,
                        open_time=_norm_utc(candle.open_time),
                        open=candle.open,
                        high=candle.high,
                        low=candle.low,
                        close=candle.close,
                        tick_volume=candle.tick_volume,
                        spread=candle.spread,
                        is_complete=candle.is_complete,
                    )
                )
        if not models:
            return 0

        engine = self._session.get_bind()
        if engine is not None and engine.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            stmt = pg_insert(MarketCandle).values(
                [
                    {
                        "symbol_id": m.symbol_id,
                        "timeframe": m.timeframe,
                        "open_time": m.open_time,
                        "open": m.open,
                        "high": m.high,
                        "low": m.low,
                        "close": m.close,
                        "tick_volume": m.tick_volume,
                        "spread": m.spread,
                        "is_complete": m.is_complete,
                    }
                    for m in models
                ]
            )
            upsert_stmt = stmt.on_conflict_do_nothing(
                constraint="uq_market_candles_symbol_id",
            )
            self._session.execute(upsert_stmt)
            return len(models)

        self._session.add_all(models)
        return len(models)

    def get_symbol(self, canonical_name: str) -> Symbol | None:
        """Retrieve a canonical symbol mapping."""
        return (
            self._session.query(Symbol)
            .filter_by(canonical_name=canonical_name)
            .one_or_none()
        )

    def get_candles(
        self,
        symbol_id: UUID,
        timeframe: str,
        limit: int = 250,
    ) -> list[MarketCandle]:
        """Retrieve recent completed candles ordered chronologically."""
        stmt = (
            select(MarketCandle)
            .where(
                MarketCandle.symbol_id == symbol_id,
                MarketCandle.timeframe == timeframe,
                MarketCandle.is_complete.is_(True),
            )
            .order_by(MarketCandle.open_time.desc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt))[::-1]

    def get_candles_dataframe(
        self,
        symbol_id: UUID,
        timeframe: str,
        limit: int = 250,
    ) -> pd.DataFrame:
        """Retrieve recent completed candles as a validated pandas DataFrame."""
        candles = self.get_candles(symbol_id, timeframe, limit=limit)
        if not candles:
            return pd.DataFrame()
        return pd.DataFrame(
            [
                {
                    "open": float(c.open),
                    "high": float(c.high),
                    "low": float(c.low),
                    "close": float(c.close),
                    "tick_volume": c.tick_volume,
                    "is_complete": c.is_complete,
                }
                for c in candles
            ],
            index=pd.to_datetime([c.open_time for c in candles], utc=True).rename(
                "open_time"
            ),
        )
