"""Transaction-aware repositories for database-backed domain entities."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.models.entities import (
    AiModelRun,
    BacktestRun,
    LearningDataset,
    MarketIndicator,
    MarketSession,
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
                select(Strategy).where(Strategy.active.is_(True)).order_by(Strategy.name)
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
        return self._session.scalar(
            select(Signal).where(Signal.idempotency_key == key)
        )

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
                select(Signal)
                .order_by(Signal.generated_at.desc())
                .limit(limit)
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
