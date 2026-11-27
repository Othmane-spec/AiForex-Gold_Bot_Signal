"""Transaction-aware repositories for database-backed domain entities."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.models.entities import (
    AiModelRun,
    BacktestRun,
    EconomicEvent,
    GoldFundamentalSentiment,
    LearningDataset,
    MarketIndicator,
    MarketSession,
    NewsImpactAnalysis,
    NewsSignalCorrelation,
    NewsTradingRestriction,
    RiskAssessment,
    Signal,
    SignalAnalysis,
    Strategy,
    Symbol,
    SystemEvent,
    TradeOutcome,
    UserExecution,
)


class SymbolRepository:
    """Persist and query canonical symbols and broker mappings."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, symbol_id: UUID) -> Symbol | None:
        return self._session.get(Symbol, symbol_id)

    def get_by_canonical(self, canonical_name: str) -> Symbol | None:
        return self._session.scalar(
            select(Symbol).where(Symbol.canonical_name == canonical_name)
        )

    def list_active(self) -> list[Symbol]:
        return list(
            self._session.scalars(
                select(Symbol)
                .where(Symbol.active.is_(True))
                .order_by(Symbol.canonical_name)
            )
        )

    def upsert_mapping(
        self,
        canonical_name: str,
        broker_symbol: str,
        instrument_type: str,
        active: bool = True,
    ) -> Symbol:
        symbol = self.get_by_canonical(canonical_name)
        if symbol is None:
            symbol = Symbol(
                canonical_name=canonical_name,
                broker_symbol=broker_symbol,
                instrument_type=instrument_type,
                active=active,
            )
            self._session.add(symbol)
        else:
            symbol.broker_symbol = broker_symbol
            symbol.instrument_type = instrument_type
            symbol.active = active
        self._session.flush()
        return symbol


class StrategyRepository:
    """Persist versioned strategy configurations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, strategy_id: UUID) -> Strategy | None:
        return self._session.get(Strategy, strategy_id)

    def get_version(self, name: str, version: str) -> Strategy | None:
        return self._session.scalar(
            select(Strategy).where(Strategy.name == name, Strategy.version == version)
        )

    def list_active(self) -> list[Strategy]:
        return list(
            self._session.scalars(
                select(Strategy)
                .where(Strategy.active.is_(True))
                .order_by(Strategy.name)
            )
        )

    def approve(self, strategy_id: UUID) -> Strategy:
        """Approve one version and deactivate other versions of the same strategy."""
        strategy = self.get(strategy_id)
        if strategy is None:
            raise KeyError(f"strategy not found: {strategy_id}")
        versions = self._session.scalars(
            select(Strategy).where(Strategy.name == strategy.name)
        )
        for version in versions:
            version.active = version.id == strategy.id
        self._session.flush()
        return strategy

    def create(
        self,
        name: str,
        version: str,
        configuration: dict[str, Any],
        active: bool = False,
    ) -> Strategy:
        strategy = Strategy(
            name=name,
            version=version,
            configuration=configuration,
            active=active,
        )
        self._session.add(strategy)
        self._session.flush()
        return strategy


class SignalRepository:
    """Persist generated signals with idempotent lookup."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, signal_id: UUID) -> Signal | None:
        return self._session.get(Signal, signal_id)

    def get_by_idempotency_key(self, key: str) -> Signal | None:
        return self._session.scalar(select(Signal).where(Signal.idempotency_key == key))

    def create(self, **fields: Any) -> Signal:
        signal = Signal(**fields)
        self._session.add(signal)
        self._session.flush()
        return signal

    def list_recent(self, limit: int = 100) -> list[Signal]:
        if limit < 1:
            raise ValueError("limit must be positive")
        return list(
            self._session.scalars(
                select(Signal).order_by(Signal.generated_at.desc()).limit(limit)
            )
        )


class SignalAnalysisRepository:
    """Persist provider analyses associated with a signal."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, **fields: Any) -> SignalAnalysis:
        analysis = SignalAnalysis(**fields)
        self._session.add(analysis)
        self._session.flush()
        return analysis

    def list_for_signal(self, signal_id: UUID) -> list[SignalAnalysis]:
        return list(
            self._session.scalars(
                select(SignalAnalysis)
                .where(SignalAnalysis.signal_id == signal_id)
                .order_by(SignalAnalysis.created_at)
            )
        )


class RiskAssessmentRepository:
    """Persist one deterministic risk assessment per signal."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_for_signal(self, signal_id: UUID) -> RiskAssessment | None:
        return self._session.scalar(
            select(RiskAssessment).where(RiskAssessment.signal_id == signal_id)
        )

    def save(self, **fields: Any) -> RiskAssessment:
        signal_id = fields["signal_id"]
        assessment = self.get_for_signal(signal_id)
        if assessment is None:
            assessment = RiskAssessment(**fields)
            self._session.add(assessment)
        else:
            for name, value in fields.items():
                setattr(assessment, name, value)
        self._session.flush()
        return assessment


class ExecutionRepository:
    """Persist manual execution reports and their closed outcomes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_execution(self, **fields: Any) -> UserExecution:
        execution = UserExecution(**fields)
        self._session.add(execution)
        self._session.flush()
        return execution

    def list_for_signal(self, signal_id: UUID) -> list[UserExecution]:
        return list(
            self._session.scalars(
                select(UserExecution)
                .where(UserExecution.signal_id == signal_id)
                .order_by(UserExecution.id)
            )
        )

    def add_outcome(self, **fields: Any) -> TradeOutcome:
        outcome = TradeOutcome(**fields)
        self._session.add(outcome)
        self._session.flush()
        return outcome

    def get_outcome(self, execution_id: UUID) -> TradeOutcome | None:
        return self._session.scalar(
            select(TradeOutcome).where(TradeOutcome.execution_id == execution_id)
        )


class AnalysisDataRepository:
    """Persist versioned indicators and market-session metadata."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_indicator(self, **fields: Any) -> MarketIndicator:
        indicator = MarketIndicator(**fields)
        self._session.add(indicator)
        self._session.flush()
        return indicator

    def add_session(self, **fields: Any) -> MarketSession:
        market_session = MarketSession(**fields)
        self._session.add(market_session)
        self._session.flush()
        return market_session


class AiRunRepository:
    """Persist auditable AI provider run metadata without raw secrets."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, **fields: Any) -> AiModelRun:
        run = AiModelRun(**fields)
        self._session.add(run)
        self._session.flush()
        return run

    def finish(
        self,
        run_id: UUID,
        status: str,
        finished_at: datetime,
        output_metadata: dict[str, Any] | None = None,
        response_hash: str | None = None,
    ) -> AiModelRun:
        run = self._session.get(AiModelRun, run_id)
        if run is None:
            raise KeyError(f"AI model run not found: {run_id}")
        run.status = status
        run.finished_at = finished_at
        run.output_metadata = output_metadata
        run.response_hash = response_hash
        self._session.flush()
        return run


class LearningAndBacktestRepository:
    """Persist versioned learning datasets and reproducible backtest runs."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_dataset(self, **fields: Any) -> LearningDataset:
        dataset = LearningDataset(**fields)
        self._session.add(dataset)
        self._session.flush()
        return dataset

    def add_backtest(self, **fields: Any) -> BacktestRun:
        run = BacktestRun(**fields)
        self._session.add(run)
        self._session.flush()
        return run

    def finish_backtest(
        self,
        run_id: UUID,
        status: str,
        finished_at: datetime,
        results: dict[str, Any] | None,
    ) -> BacktestRun:
        run = self._session.get(BacktestRun, run_id)
        if run is None:
            raise KeyError(f"backtest run not found: {run_id}")
        run.status = status
        run.finished_at = finished_at
        run.results = results
        self._session.flush()
        return run


class SystemEventRepository:
    """Persist operational audit events and apply explicit retention."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, **fields: Any) -> SystemEvent:
        event = SystemEvent(**fields)
        self._session.add(event)
        self._session.flush()
        return event

    def list_since(
        self, occurred_after: datetime, limit: int = 500
    ) -> list[SystemEvent]:
        if limit < 1:
            raise ValueError("limit must be positive")
        return list(
            self._session.scalars(
                select(SystemEvent)
                .where(SystemEvent.occurred_at >= occurred_after)
                .order_by(SystemEvent.occurred_at.desc())
                .limit(limit)
            )
        )

    def delete_before(self, cutoff: datetime) -> int:
        event_ids = list(
            self._session.scalars(
                select(SystemEvent.id).where(SystemEvent.occurred_at < cutoff)
            )
        )
        if not event_ids:
            return 0
        self._session.execute(delete(SystemEvent).where(SystemEvent.id.in_(event_ids)))
        return len(event_ids)


class EconomicEventRepository:
    """Persist and query economic events, impact analyses, and news restrictions."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_key(self, event_key: str) -> EconomicEvent | None:
        return self._session.scalar(
            select(EconomicEvent).where(EconomicEvent.event_key == event_key)
        )

    def upsert_event(
        self,
        *,
        event_key: str,
        title: str,
        scheduled_at: datetime,
        impact_level: str,
        country: str = "USD",
        currency: str = "USD",
        previous_value: Any = None,
        previous_raw: str | None = None,
        forecast_value: Any = None,
        forecast_raw: str | None = None,
        actual_value: Any = None,
        actual_raw: str | None = None,
        status: str = "SCHEDULED",
        source: str = "FOREX_FACTORY",
        raw_payload: dict[str, Any] | None = None,
    ) -> EconomicEvent:
        event = self.get_by_key(event_key)
        now = (
            datetime.now(scheduled_at.tzinfo)
            if scheduled_at.tzinfo
            else datetime.utcnow()
        )
        if event is None:
            event = EconomicEvent(
                event_key=event_key,
                title=title,
                country=country,
                currency=currency,
                scheduled_at=scheduled_at,
                impact_level=impact_level.upper(),
                previous_value=previous_value,
                previous_raw=previous_raw,
                forecast_value=forecast_value,
                forecast_raw=forecast_raw,
                actual_value=actual_value,
                actual_raw=actual_raw,
                status=status.upper(),
                source=source,
                raw_payload=raw_payload,
                created_at=now,
                updated_at=now,
            )
            self._session.add(event)
        else:
            event.title = title
            event.impact_level = impact_level.upper()
            if previous_value is not None:
                event.previous_value = previous_value
            if previous_raw is not None:
                event.previous_raw = previous_raw
            if forecast_value is not None:
                event.forecast_value = forecast_value
            if forecast_raw is not None:
                event.forecast_raw = forecast_raw
            if actual_value is not None:
                event.actual_value = actual_value
            if actual_raw is not None:
                event.actual_raw = actual_raw
            event.status = status.upper()
            event.raw_payload = raw_payload or event.raw_payload
            event.updated_at = now

        self._session.flush()
        return event

    def list_upcoming(
        self,
        now: datetime,
        window: Any = None,
        impact_levels: tuple[str, ...] | None = None,
        currency: str = "USD",
    ) -> list[EconomicEvent]:
        from datetime import timedelta

        cutoff = now + (window if window is not None else timedelta(hours=48))
        query = (
            select(EconomicEvent)
            .where(
                EconomicEvent.currency == currency,
                EconomicEvent.scheduled_at >= now,
                EconomicEvent.scheduled_at <= cutoff,
            )
            .order_by(EconomicEvent.scheduled_at.asc())
        )
        if impact_levels:
            query = query.where(EconomicEvent.impact_level.in_(impact_levels))
        return list(self._session.scalars(query))

    def list_in_range(
        self,
        start_time: datetime,
        end_time: datetime,
        currency: str = "USD",
    ) -> list[EconomicEvent]:
        query = (
            select(EconomicEvent)
            .where(
                EconomicEvent.currency == currency,
                EconomicEvent.scheduled_at >= start_time,
                EconomicEvent.scheduled_at <= end_time,
            )
            .order_by(EconomicEvent.scheduled_at.asc())
        )
        return list(self._session.scalars(query))

    def record_impact_analysis(
        self,
        *,
        event_id: UUID,
        analyzed_at: datetime,
        surprise_magnitude: Any,
        fed_policy_impact: str,
        gold_bias: str,
        fundamental_score: int,
        confidence_score: int,
        narrative: str,
        analysis_metadata: dict[str, Any] | None = None,
    ) -> NewsImpactAnalysis:
        analysis = NewsImpactAnalysis(
            event_id=event_id,
            analyzed_at=analyzed_at,
            surprise_magnitude=surprise_magnitude,
            fed_policy_impact=fed_policy_impact,
            gold_bias=gold_bias,
            fundamental_score=fundamental_score,
            confidence_score=confidence_score,
            narrative=narrative,
            analysis_metadata=analysis_metadata or {},
        )
        self._session.add(analysis)
        self._session.flush()
        return analysis

    def get_latest_sentiment(self) -> GoldFundamentalSentiment | None:
        return self._session.scalar(
            select(GoldFundamentalSentiment)
            .order_by(GoldFundamentalSentiment.calculated_at.desc())
            .limit(1)
        )

    def record_sentiment(
        self,
        *,
        calculated_at: datetime,
        current_bias: str,
        net_score: int,
        real_yield_factor: Any = None,
        dxy_momentum_factor: Any = None,
        regime: str = "NEUTRAL",
        sentiment_metadata: dict[str, Any] | None = None,
    ) -> GoldFundamentalSentiment:
        sentiment = GoldFundamentalSentiment(
            calculated_at=calculated_at,
            current_bias=current_bias,
            net_score=net_score,
            real_yield_factor=real_yield_factor,
            dxy_momentum_factor=dxy_momentum_factor,
            regime=regime,
            sentiment_metadata=sentiment_metadata or {},
        )
        self._session.add(sentiment)
        self._session.flush()
        return sentiment

    def record_restriction(
        self,
        *,
        event_id: UUID | None,
        blackout_start: datetime,
        blackout_end: datetime,
        restriction_status: str,
        reason: str,
        extended_for_stability: bool = False,
        exit_spread: Any = None,
        exit_atr_ratio: Any = None,
        actual_resumed_at: datetime | None = None,
    ) -> NewsTradingRestriction:
        now = (
            datetime.now(blackout_start.tzinfo)
            if blackout_start.tzinfo
            else datetime.utcnow()
        )
        restriction = NewsTradingRestriction(
            event_id=event_id,
            blackout_start=blackout_start,
            blackout_end=blackout_end,
            actual_resumed_at=actual_resumed_at,
            restriction_status=restriction_status,
            extended_for_stability=extended_for_stability,
            exit_spread=exit_spread,
            exit_atr_ratio=exit_atr_ratio,
            reason=reason,
            created_at=now,
        )
        self._session.add(restriction)
        self._session.flush()
        return restriction

    def get_active_restrictions(self, now: datetime) -> list[NewsTradingRestriction]:
        return list(
            self._session.scalars(
                select(NewsTradingRestriction)
                .where(
                    NewsTradingRestriction.blackout_start <= now,
                    NewsTradingRestriction.blackout_end >= now,
                    NewsTradingRestriction.restriction_status.in_(
                        ["ACTIVE", "STABILIZATION_HOLD"]
                    ),
                )
                .order_by(NewsTradingRestriction.blackout_start.desc())
            )
        )

    def record_signal_correlation(
        self,
        *,
        signal_id: UUID,
        technical_score: int,
        fundamental_score: int,
        news_risk_score: int,
        alignment_status: str,
        decision_override: str,
        impact_analysis_id: UUID | None = None,
        sentiment_id: UUID | None = None,
        notes: str | None = None,
    ) -> NewsSignalCorrelation:
        now = datetime.utcnow()
        corr = NewsSignalCorrelation(
            signal_id=signal_id,
            impact_analysis_id=impact_analysis_id,
            sentiment_id=sentiment_id,
            technical_score=technical_score,
            fundamental_score=fundamental_score,
            news_risk_score=news_risk_score,
            alignment_status=alignment_status,
            decision_override=decision_override,
            notes=notes,
            created_at=now,
        )
        self._session.add(corr)
        self._session.flush()
        return corr

    def list_signal_correlations(self, limit: int = 100) -> list[NewsSignalCorrelation]:
        return list(
            self._session.scalars(
                select(NewsSignalCorrelation)
                .order_by(NewsSignalCorrelation.created_at.desc())
                .limit(limit)
            )
        )
