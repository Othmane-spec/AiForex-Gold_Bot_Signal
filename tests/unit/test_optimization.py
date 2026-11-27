"""Unit tests for the Trading Signal Optimization engines and API endpoints."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import get_settings
from app.database.models.entities import (
    PerformanceTrade,
    RiskAssessment,
    Signal,
    TradeExit,
)
from app.learning.signal_scorer import SignalQualityScorer
from app.learning.strategy_optimizer import StrategyOptimizer
from app.learning.tp_optimizer import TakeProfitOptimizer
from app.main import app


def _create_mock_signal(
    strategy_name: str = "EMA_PULLBACK",
    trading_session: str = "LONDON",
    confidence: Decimal = Decimal("0.75"),
    market_regime: str = "BULLISH_TREND",
) -> Signal:
    now = datetime.now(UTC)
    sig = MagicMock(spec=Signal)
    sig.id = uuid4()
    sig.strategy_name = strategy_name
    sig.trading_session = trading_session
    sig.confidence = confidence
    sig.performance_metadata = {"market_regime": market_regime}
    sig.direction = "BUY"
    sig.generated_at = now
    sig.expires_at = now + timedelta(hours=4)
    return sig


def _create_mock_trade(
    signal: Signal,
    outcome: str = "WIN",
    realized_r: Decimal = Decimal("0.40"),
    mfe_r: float = 1.2,
    mae_r: float = 0.3,
) -> PerformanceTrade:
    pt = MagicMock(spec=PerformanceTrade)
    pt.id = uuid4()
    pt.signal_id = signal.id
    pt.outcome = outcome
    pt.realized_r = realized_r
    pt.realized_pnl = realized_r * Decimal("500")
    pt.performance_metadata = {
        "mfe_r": mfe_r,
        "mae_r": mae_r,
        "bars_held": 4,
    }
    return pt


def test_take_profit_optimizer_empty_trades() -> None:
    session = MagicMock()
    session.execute.return_value.all.return_value = []

    optimizer = TakeProfitOptimizer()
    summary = optimizer.analyze(session)

    assert summary.total_trades == 0
    assert summary.tp1_hit_rate == Decimal("0")
    assert summary.reversal_rate_after_tp1 == Decimal("0")
    assert "<1.0R" in summary.mfe_distribution


def test_take_profit_optimizer_hit_rates_and_reversals() -> None:
    sig1 = _create_mock_signal()
    pt1 = _create_mock_trade(
        sig1, outcome="PARTIAL_WIN", realized_r=Decimal("0.40"), mfe_r=1.2
    )
    exit_tp1 = MagicMock(spec=TradeExit)
    exit_tp1.target = "TP1"
    exit_be = MagicMock(spec=TradeExit)
    exit_be.target = "BE"

    sig2 = _create_mock_signal()
    pt2 = _create_mock_trade(
        sig2, outcome="LOSS", realized_r=Decimal("-1.00"), mfe_r=0.4
    )
    exit_sl = MagicMock(spec=TradeExit)
    exit_sl.target = "SL"

    session = MagicMock()
    session.execute.return_value.all.return_value = [(pt1, sig1), (pt2, sig2)]

    call_count = 0

    def mock_scalars(stmt):
        nonlocal call_count
        call_count += 1
        mock_result = MagicMock()
        # Return exits based on call order (1st call for pt1, 2nd call for pt2)
        if call_count == 1:
            mock_result.all.return_value = [exit_tp1, exit_be]
        else:
            mock_result.all.return_value = [exit_sl]
        return mock_result

    session.scalars.side_effect = mock_scalars

    optimizer = TakeProfitOptimizer()
    summary = optimizer.analyze(session)

    assert summary.total_trades == 2
    assert summary.tp1_hit_rate > Decimal("0")
    assert summary.average_mfe_r == Decimal("0.8")
    assert len(summary.reversal_insights) > 0


def test_strategy_optimizer_empty_trades() -> None:
    session = MagicMock()
    session.execute.return_value.all.return_value = []

    optimizer = StrategyOptimizer()
    benchmarks = optimizer.compare(session)

    assert benchmarks == []


def test_strategy_optimizer_comparison() -> None:
    sig1 = _create_mock_signal(strategy_name="EMA_PULLBACK", trading_session="LONDON")
    pt1 = _create_mock_trade(sig1, outcome="WIN", realized_r=Decimal("0.50"))

    sig2 = _create_mock_signal(
        strategy_name="LIQUIDITY_SWEEP_MSS", trading_session="NEW_YORK"
    )
    pt2 = _create_mock_trade(sig2, outcome="LOSS", realized_r=Decimal("-1.00"))

    session = MagicMock()
    session.execute.return_value.all.return_value = [(pt1, sig1), (pt2, sig2)]
    session.scalars.return_value.all.return_value = []

    optimizer = StrategyOptimizer()
    benchmarks = optimizer.compare(session)

    assert len(benchmarks) == 2
    strat_map = {b.strategy_name: b for b in benchmarks}
    assert "EMA_PULLBACK" in strat_map
    assert strat_map["EMA_PULLBACK"].win_rate == Decimal("100.0")
    assert strat_map["EMA_PULLBACK"].realized_r == Decimal("0.50")
    assert "LIQUIDITY_SWEEP_MSS" in strat_map
    assert strat_map["LIQUIDITY_SWEEP_MSS"].win_rate == Decimal("0.0")
    assert strat_map["LIQUIDITY_SWEEP_MSS"].realized_r == Decimal("-1.00")


def test_signal_quality_scorer_calibration_and_correlation() -> None:
    # 2 signals with different confidences and realized R
    sig1 = _create_mock_signal(confidence=Decimal("0.78"))
    pt1 = _create_mock_trade(sig1, outcome="WIN", realized_r=Decimal("1.50"))

    sig2 = _create_mock_signal(confidence=Decimal("0.65"))
    pt2 = _create_mock_trade(sig2, outcome="LOSS", realized_r=Decimal("-1.00"))

    ra = MagicMock(spec=RiskAssessment)
    ra.decision = "REJECTED"
    ra.reasons = ["spread exceeds configured maximum"]

    session = MagicMock()
    session.execute.return_value.all.return_value = [(pt1, sig1), (pt2, sig2)]
    session.scalars.return_value.all.return_value = [ra]

    scorer = SignalQualityScorer()
    report = scorer.evaluate(session)

    assert report.total_evaluated == 2
    assert report.correlation_coefficient > Decimal("0")  # Positive correlation
    assert "spread exceeds configured maximum" in report.rejections_by_reason
    assert report.rejections_by_reason["spread exceeds configured maximum"] == 1


def test_dashboard_optimization_endpoints_require_token() -> None:
    client = TestClient(app)

    res1 = client.get("/api/dashboard/optimization/tp-analytics")
    assert res1.status_code == 401

    res2 = client.get("/api/dashboard/optimization/strategy-benchmark")
    assert res2.status_code == 401

    res3 = client.get("/api/dashboard/optimization/score-calibration")
    assert res3.status_code == 401


def test_dashboard_optimization_endpoints_with_valid_token(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "dashboard_read_token",
        SecretStr("test-dashboard-token"),
    )
    mock_session = MagicMock()
    mock_session.execute.return_value.all.return_value = []
    mock_session.scalars.return_value.all.return_value = []
    monkeypatch.setattr("app.api.dashboard._dashboard_session", lambda: mock_session)

    headers = {"Authorization": "Bearer test-dashboard-token"}
    client = TestClient(app)

    res1 = client.get("/api/dashboard/optimization/tp-analytics", headers=headers)
    assert res1.status_code == 200
    data1 = res1.json()
    assert "total_trades" in data1
    assert "tp1_hit_rate" in data1
    assert "reversal_insights" in data1

    res2 = client.get("/api/dashboard/optimization/strategy-benchmark", headers=headers)
    assert res2.status_code == 200
    data2 = res2.json()
    assert isinstance(data2, list)

    res3 = client.get("/api/dashboard/optimization/score-calibration", headers=headers)
    assert res3.status_code == 200
    data3 = res3.json()
    assert "buckets" in data3
    assert "correlation_coefficient" in data3
    assert "rejections_by_reason" in data3
