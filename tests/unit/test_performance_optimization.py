"""Phase 6 performance tests: N+1 elimination, pagination, cache, indexes, timing."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.api.dashboard import (
    _dashboard_cache,
    get_loss_analysis,
    list_performance_trades,
    list_signals,
)
from app.database.models.base import Base
from app.database.models.entities import (
    MarketCandle,
    PerformanceTrade,
    Signal,
    Strategy,
    Symbol,
)
from app.main import app


def _seed_losing_trades(engine_url: str = "sqlite+pysqlite:///:memory:") -> tuple:
    engine = create_engine(engine_url, future=True)
    Base.metadata.create_all(engine)
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    with Session(engine) as session:
        sym = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSD",
            instrument_type="METAL",
            active=True,
        )
        strat = Strategy(
            name="EMA_PULLBACK",
            version="2.0.0",
            configuration={},
            active=True,
        )
        session.add_all([sym, strat])
        session.flush()

        for idx in range(6):
            opened = now - timedelta(hours=20 - idx * 2)
            closed = opened + timedelta(minutes=30)
            sig = Signal(
                symbol_id=sym.id,
                strategy_id=strat.id,
                timeframe="M15",
                direction="BUY",
                status="VALIDATED",
                idempotency_key=f"perf-test-{idx}-{uuid4()}",
                entry_min=Decimal("2650.00"),
                entry_max=Decimal("2650.50"),
                stop_loss=Decimal("2645.00"),
                take_profit=Decimal("2660.00"),
                risk_reward=Decimal("2.00"),
                confidence=Decimal("0.85"),
                strategy_name="EMA_PULLBACK",
                trading_session="LONDON",
                generated_at=opened - timedelta(minutes=15),
                expires_at=opened + timedelta(hours=4),
            )
            session.add(sig)
            session.flush()

            trade = PerformanceTrade(
                signal_id=sig.id,
                source="SIMULATED",
                status="CLOSED",
                outcome="LOSS",
                entry_price=Decimal("2650.25"),
                realized_pnl=Decimal("-100.00"),
                realized_r=Decimal("-1.00"),
                opened_at=opened,
                closed_at=closed,
            )
            session.add(trade)

        # Seed M15 candles spanning the whole 24h window
        for step in range(96):
            ts = now - timedelta(hours=28) + timedelta(minutes=15 * step)
            session.add(
                MarketCandle(
                    symbol_id=sym.id,
                    timeframe="M15",
                    open_time=ts,
                    open=Decimal("2650.00"),
                    high=Decimal("2652.00"),
                    low=Decimal("2644.00"),
                    close=Decimal("2648.00"),
                    tick_volume=100,
                    is_complete=True,
                )
            )
        session.commit()

    return engine


def test_loss_analysis_avoids_n_plus_1_queries_and_uses_cache(monkeypatch) -> None:
    engine = _seed_losing_trades()
    session_factory = sessionmaker(bind=engine, future=True)
    _dashboard_cache.clear()
    monkeypatch.setattr("app.api.dashboard._dashboard_session", session_factory)

    queries: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _count_queries(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    reports = get_loss_analysis(limit=50, offset=0)
    assert len(reports) == 6
    # 1 query for losing trades + 1 batched query for candles (O(1), not 1 + 6)
    assert len(queries) == 2

    # Second call with same pagination must hit TTL cache (0 DB queries)
    queries.clear()
    cached_reports = get_loss_analysis(limit=50, offset=0)
    assert len(cached_reports) == 6
    assert len(queries) == 0


def test_pagination_on_loss_analysis_trades_and_signals(monkeypatch) -> None:
    engine = _seed_losing_trades()
    session_factory = sessionmaker(bind=engine, future=True)
    _dashboard_cache.clear()
    monkeypatch.setattr("app.api.dashboard._dashboard_session", session_factory)

    page1 = get_loss_analysis(limit=2, offset=0)
    page2 = get_loss_analysis(limit=2, offset=2)
    assert len(page1) == 2
    assert len(page2) == 2
    assert page1[0].trade_id != page2[0].trade_id

    trades_p1 = list_performance_trades(limit=2, offset=0, source="SIMULATED")
    trades_p2 = list_performance_trades(limit=2, offset=2, source="SIMULATED")
    assert len(trades_p1) == 2
    assert len(trades_p2) == 2
    assert trades_p1[0].id != trades_p2[0].id

    sig_page = list_signals(limit=2, offset=0, deduplicate=False)
    assert sig_page.total == 6
    assert len(sig_page.items) == 2


def test_performance_indexes_declared_in_metadata() -> None:
    expected = {
        "signals": "ix_signals_status_generated",
        "signal_analyses": "ix_signal_analyses_signal_id",
        "risk_assessments": "ix_risk_assessments_signal_id",
        "trade_exits": "ix_trade_exits_trade_id",
        "performance_trades": "ix_performance_trades_signal_id",
        "notification_deliveries": "ix_notification_deliveries_lookup",
    }
    for table_name, index_name in expected.items():
        table = Base.metadata.tables[table_name]
        index_names = {idx.name for idx in table.indexes}
        assert index_name in index_names, f"Missing {index_name} on {table_name}"


def test_api_latency_header_and_prometheus_histogram() -> None:
    client = TestClient(app)
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert "X-Process-Time-Ms" in health_resp.headers
    assert float(health_resp.headers["X-Process-Time-Ms"]) >= 0.0

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "http_request_duration_seconds" in metrics_resp.text
