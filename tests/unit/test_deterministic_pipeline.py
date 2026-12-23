"""Analysis-to-risk pipeline tests."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.analysis.market_structure import MarketStructure
from app.analysis.multi_timeframe import MultiTimeframeAnalysis
from app.database.models.base import Base
from app.database.models.entities import RiskAssessment
from app.market_data.types import SymbolSpecification
from app.pipeline.deterministic import (
    DeterministicSignalPipeline,
    SignalPipelineInput,
)
from app.risk.risk_engine import RiskEngine
from app.strategies.strategy_engine import StrategyEngine
from app.strategies.strategy_registry import StrategyRegistry
from app.strategies.trend_pullback import TrendPullbackStrategy


def _structure(trend: str) -> MarketStructure:
    return MarketStructure(
        trend=trend,
        swing_high=2020.0,
        swing_low=1980.0,
        bos=None,
        choch=None,
        support=1980.0,
        resistance=2020.0,
        liquidity_sweep=None,
    )


def _values() -> SignalPipelineInput:
    index = pd.date_range("2026-01-01", periods=220, freq="h", tz="UTC")
    frame = pd.DataFrame(
        {
            "open": 2000.0,
            "high": 2010.0,
            "low": 1990.0,
            "close": 2000.0,
            "is_complete": True,
        },
        index=index,
    )
    return SignalPipelineInput(
        symbol="XAUUSD",
        symbol_id=uuid4(),
        strategy_id=uuid4(),
        strategy_name="trend_pullback",
        h1=frame,
        m15=frame,
        bid=Decimal("2000"),
        ask=Decimal("2001"),
        max_spread=Decimal("3"),
        min_risk_reward=Decimal("2"),
        rr_basis="FINAL_TARGET",
        m15_pullback=True,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        account_equity=Decimal("10000"),
        risk_per_trade=Decimal("0.005"),
        max_risk_per_trade=Decimal("0.01"),
        simultaneous_trades=0,
        max_simultaneous_trades=2,
        daily_drawdown=Decimal("0.01"),
        max_daily_drawdown=Decimal("0.02"),
        symbol_specification=SymbolSpecification(
            symbol="XAUUSDm",
            point=Decimal("0.01"),
            tick_size=Decimal("0.1"),
            tick_value=Decimal("1"),
            contract_size=Decimal("100"),
            volume_min=Decimal("0.01"),
            volume_max=Decimal("100"),
            volume_step=Decimal("0.01"),
            currency_profit="USD",
        ),
        prices_are_stale=False,
        idempotency_key="pipeline-test-1",
        generated_at=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=15),
    )


def _analysis() -> MultiTimeframeAnalysis:
    indicators = pd.DataFrame({"atr_14": [Decimal("10")]})
    return MultiTimeframeAnalysis(
        h1=_structure("BULLISH"),
        m15=_structure("BULLISH"),
        h1_indicators=indicators,
        m15_indicators=indicators,
    )


def _pipeline() -> DeterministicSignalPipeline:
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    return DeterministicSignalPipeline(strategy_engine, RiskEngine())


def test_pipeline_persists_only_after_risk_gate() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    values = _values()

    with patch(
        "app.pipeline.deterministic.analyze_multi_timeframe", return_value=_analysis()
    ):
        with Session(engine) as session:
            result = _pipeline().evaluate_and_persist(values, session)
            session.commit()

            assert result.strategy.decision == "BUY"
            assert result.risk is not None and result.risk.accepted
            assert result.signal is not None
            assert result.signal.status == "VALIDATED"
            assert session.scalar(select(RiskAssessment)) is not None


def test_pipeline_rejects_stale_prices_before_validation() -> None:
    values = _values()
    values = replace(values, prices_are_stale=True)

    with patch(
        "app.pipeline.deterministic.analyze_multi_timeframe", return_value=_analysis()
    ):
        result = _pipeline().evaluate(values)

    assert result.risk is not None
    assert not result.risk.accepted
    assert "prices are stale" in result.risk.reasons


def test_phase4_pipeline_rejects_no_structural_objective() -> None:
    values = replace(_values(), rr_basis="NET_WEIGHTED")
    with patch(
        "app.pipeline.deterministic.analyze_multi_timeframe", return_value=_analysis()
    ):
        result = _pipeline().evaluate(values)
    assert result.risk is None
    assert result.strategy.decision == "NO_TRADE"
    assert "confirmed H1" in result.strategy.reason


def test_phase4_pipeline_structural_rr_gate() -> None:
    for level, accepted in ((2050.0, False), (2070.0, True)):
        values = _values()
        h1 = values.h1.copy()
        h1.loc[h1.index[-5], "high"] = level
        values = replace(
            values,
            h1=h1,
            generated_at=h1.index[-1].to_pydatetime() + timedelta(hours=1),
            rr_basis="NET_WEIGHTED",
        )
        with patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis(),
        ):
            result = _pipeline().evaluate(values)
        assert result.risk is not None and result.risk.plan is not None
        assert result.risk.accepted is accepted
        assert (result.risk.plan.net_weighted_rr >= values.min_risk_reward) is accepted
        assert result.strategy.take_profit_2 == Decimal(str(level))
        assert result.strategy.take_profit_3 is None
