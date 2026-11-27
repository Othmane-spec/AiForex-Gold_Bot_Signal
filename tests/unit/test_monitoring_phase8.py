"""Phase 8 operational health checks and Prometheus metrics tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dashboard import _dashboard_cache
from app.config import get_settings
from app.database.models.base import Base
from app.database.models.entities import (
    AiModelRun,
    MarketCandle,
    NotificationDelivery,
    Signal,
    Strategy,
    Symbol,
)
from app.main import app
from app.monitoring.health import OperationalStatusService
from app.monitoring.metrics import TradingMetrics


def _seed_telemetry_db(candle_age_minutes: int = 5, *, ai_error: bool = False):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)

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

        session.add(
            MarketCandle(
                symbol_id=sym.id,
                timeframe="M15",
                open_time=now - timedelta(minutes=candle_age_minutes),
                open=Decimal("2650"),
                high=Decimal("2651"),
                low=Decimal("2649"),
                close=Decimal("2650.5"),
                tick_volume=100,
                is_complete=True,
            )
        )
        sig = Signal(
            symbol_id=sym.id,
            strategy_id=strat.id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key=f"mon-{uuid4()}",
            entry_min=Decimal("2650"),
            entry_max=Decimal("2650.5"),
            stop_loss=Decimal("2645"),
            take_profit=Decimal("2660"),
            risk_reward=Decimal("2.0"),
            confidence=Decimal("0.85"),
            generated_at=now - timedelta(minutes=10),
            expires_at=now + timedelta(hours=3),
        )
        session.add(sig)
        session.flush()

        session.add(
            AiModelRun(
                signal_id=sig.id,
                provider="nvidia",
                model="mistral-large",
                status="ERROR" if ai_error else "OK",
                request_hash="req-hash-1",
                input_metadata={"prompt_version": "1.0"},
                started_at=now - timedelta(minutes=10),
                finished_at=now - timedelta(minutes=10),
            )
        )
        session.add(
            NotificationDelivery(
                event_key=f"new-signal:{sig.id}:42",
                event_type="NEW_SIGNAL",
                signal_id=sig.id,
                chat_id="42",
                telegram_message_id=1234,
                status="SENT",
                attempts=1,
                sent_at=now - timedelta(minutes=9),
                created_at=now - timedelta(minutes=9),
            )
        )
        session.commit()

    return engine, now


def test_operational_status_healthy_and_degraded_states() -> None:
    engine_ok, now = _seed_telemetry_db(candle_age_minutes=5, ai_error=False)
    service = OperationalStatusService(max_candle_age_seconds=1800)

    with Session(engine_ok) as session:
        snap = service.evaluate(session, now=now)
        assert snap.overall_status == "healthy"
        by_name = {c.name: c for c in snap.components}
        assert by_name["database"].status == "healthy"
        assert by_name["mt5_market_data"].status == "healthy"
        assert by_name["ai_providers"].status == "healthy"
        assert by_name["telegram_lifecycle"].status == "healthy"

    engine_deg, now_deg = _seed_telemetry_db(candle_age_minutes=90, ai_error=True)
    with Session(engine_deg) as session:
        snap_deg = service.evaluate(session, now=now_deg)
        assert snap_deg.overall_status == "degraded"
        by_name_deg = {c.name: c for c in snap_deg.components}
        assert by_name_deg["mt5_market_data"].status == "degraded"
        assert by_name_deg["ai_providers"].status == "degraded"


def test_dashboard_system_health_endpoint_auth_and_payload(monkeypatch) -> None:
    engine, _ = _seed_telemetry_db(candle_age_minutes=5, ai_error=False)
    session_factory = sessionmaker(bind=engine, future=True)
    _dashboard_cache.clear()
    monkeypatch.setattr("app.api.dashboard._dashboard_session", session_factory)

    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "dashboard_read_token",
        SecretStr("test-dashboard-token"),
    )

    client = TestClient(app)
    unauth = client.get("/api/dashboard/system/health")
    assert unauth.status_code == 401

    resp = client.get(
        "/api/dashboard/system/health",
        headers={"Authorization": "Bearer test-dashboard-token"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["overall_status"] == "healthy"
    assert len(body["components"]) == 4


def test_trading_metrics_multiple_instantiations_and_lifecycle_counter() -> None:
    m1 = TradingMetrics()
    m2 = TradingMetrics()
    m1.lifecycle_events.labels(event_type="TRADE_LIVE").inc()
    m2.mt5_collection_errors.labels(component="tick").inc()
    assert m1.lifecycle_events is m2.lifecycle_events
