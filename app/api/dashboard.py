"""Authenticated, read-only dashboard API."""

import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from secrets import compare_digest
from threading import Lock
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models.entities import (
    EconomicEvent,
    MarketCandle,
    NewsImpactAnalysis,
    NotificationDelivery,
    NotificationPreference,
    PerformanceTrade,
    RiskAssessment,
    Signal,
    Symbol,
    TradeExit,
)
from app.database.repositories import EconomicEventRepository
from app.database.session import create_session_factory
from app.learning.loss_analyzer import ForensicLossAnalyzer
from app.learning.parameter_advisor import ParameterAdvisor
from app.learning.pattern_detector import PatternDetector
from app.learning.signal_scorer import SignalQualityScorer
from app.learning.strategy_optimizer import StrategyOptimizer
from app.learning.tp_optimizer import TakeProfitOptimizer
from app.learning.tp_sl_backtester import TpSlBacktestEngine
from app.logging_config import get_recent_logs
from app.monitoring.health import OperationalStatusService
from app.performance.broker_history import VERSION as RECONCILIATION_VERSION
from app.performance.metrics import MetricTrade, calculate_metrics
from app.performance.outcome_engine import VERSION as SIMULATION_VERSION
from app.performance.simulation import simulation_pnl_usd
from app.telegram.authorization import TelegramAuthorization
from app.telegram.branding import TelegramBrandingService
from app.telegram.delivery import (
    NotificationDeliveryManager,
    NotificationPreferenceRepository,
    NotificationTask,
)
from app.telegram.formatter import TelegramMessageFormatter
from app.telegram.notifications import HttpTelegramSender
from app.telegram.reports import DailyReportService, WeeklyReportService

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
    weighted_net_rr: Decimal | None = None
    gross_weighted_r: Decimal | None = None
    rr_basis: str | None = None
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


class DashboardPerformancePoint(BaseModel):
    """One daily closed-trade performance point."""

    date: str
    pnl: Decimal
    wins: int
    losses: int


class DashboardPerformance(BaseModel):
    """Aggregated performance from actual or simulated trades."""

    days: int
    total_closed: int
    wins: int
    losses: int
    win_rate: Decimal
    total_pnl: Decimal
    average_r_multiple: Decimal
    daily: list[DashboardPerformancePoint]
    profit_factor: Decimal = Decimal("0")
    maximum_drawdown_r: Decimal = Decimal("0")
    break_even: int = 0
    partial_wins: int = 0
    open_trades: int = 0
    expired_signals: int = 0
    pending_signals: int = 0
    ambiguous_trades: int = 0
    data_unavailable: int = 0
    unmatched_trades: int = 0
    simulation_version: str | None = None
    simulation_versions: dict[str, int] = Field(default_factory=dict)
    cancelled_trades: int = 0
    source: str = "ALL"
    tp1_hit_rate: Decimal = Decimal("0")
    tp2_hit_rate: Decimal = Decimal("0")
    tp3_hit_rate: Decimal = Decimal("0")
    sl_hit_rate: Decimal = Decimal("0")
    total_entered: int = 0
    unique_setups_count: int = 0
    unique_win_rate: Decimal = Decimal("0")
    unique_net_r: Decimal = Decimal("0")


class DashboardTrade(BaseModel):
    """Auditable performance row for the dashboard history table."""

    id: UUID
    signal_id: UUID
    source: str
    simulation_version: str | None = None
    pnl_source: str | None = None
    partial_tp_allocations: list[str] | None = None
    reconciliation_status: str | None = None
    pnl_currency: str | None = None
    legacy_status: str | None = None
    broker_deal_count: int | None = None
    broker_net_pnl: Decimal | None = None
    status: str
    outcome: str
    strategy: str | None
    session: str | None
    direction: str
    entry_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit_1: Decimal | None = None
    take_profit_2: Decimal | None = None
    take_profit_3: Decimal | None = None
    tp1_hit: str = "NOT HIT"
    tp2_hit: str = "NOT HIT"
    tp3_hit: str = "NOT HIT"
    sl_hit: str = "NOT HIT"
    realized_pnl: Decimal | None = None
    realized_r: Decimal | None = None
    opened_at: datetime | None = None
    closed_at: datetime | None = None


class DashboardBreakdown(BaseModel):
    """Performance aggregate grouped by strategy or trading session."""

    group: str
    total_trades: int
    wins: int
    losses: int
    win_rate: Decimal
    profit_factor: Decimal
    average_r: Decimal


class DashboardTpAnalyticsSummary(BaseModel):
    """Empirical Take Profit and post-TP1 reversal analytics summary."""

    total_trades: int
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    tp3_hit_rate: Decimal
    sl_hit_rate: Decimal
    reversal_rate_after_tp1: Decimal
    average_mfe_r: Decimal
    average_mae_r: Decimal
    mfe_distribution: dict[str, int]
    by_strategy: list[dict[str, Any]]
    by_session: list[dict[str, Any]]
    reversal_insights: list[str]


class DashboardStrategyBenchmark(BaseModel):
    """Empirical strategy comparison benchmark across regimes and sessions."""

    strategy_name: str
    total_trades: int
    wins: int
    losses: int
    win_rate: Decimal
    realized_r: Decimal
    average_r: Decimal
    profit_factor: Decimal
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    best_session: str
    worst_session: str
    optimal_regime: str
    recurrent_weakness: str


class DashboardScoreCalibrationBucket(BaseModel):
    """Score calibration cohort for confidence scoring."""

    score_range: str
    total_signals: int
    win_rate: Decimal
    average_r: Decimal
    profit_factor: Decimal


class DashboardSignalQualityReport(BaseModel):
    """Signal quality report with score calibration and risk rejections."""

    buckets: list[DashboardScoreCalibrationBucket]
    correlation_coefficient: Decimal
    total_evaluated: int
    rejections_by_reason: dict[str, int]
    recommendation: str


class DashboardLogEntry(BaseModel):
    """Safe operational log entry for the dashboard."""

    timestamp: datetime
    level: str
    logger: str
    message: str


class DashboardLossReport(BaseModel):
    """Forensic autopsy of a single losing trade."""

    trade_id: str
    signal_id: str
    symbol: str
    direction: str
    strategy_name: str
    session_name: str
    opened_at: datetime
    closed_at: datetime
    entry_price: Decimal
    stop_loss: Decimal
    mfe: Decimal
    mae: Decimal
    realized_r: Decimal
    sl_distance_points: Decimal
    atr_at_entry: Decimal
    sl_to_atr_ratio: Decimal
    primary_failure_factor: str
    contributing_factors: list[str]
    evidence: dict[str, Any]


class DashboardPattern(BaseModel):
    """Statistically validated recurring failure pattern."""

    pattern_id: str
    name: str
    description: str
    sample_support: int
    correlation_pct: Decimal
    is_statistically_significant: bool
    affected_strategies: list[str]
    affected_sessions: list[str]
    recommendation_summary: str


class DashboardRecommendation(BaseModel):
    """Bounded strategy parameter recommendation."""

    recommendation_id: str
    strategy_name: str
    parameter_name: str
    current_value: str
    recommended_value: str
    reasoning: str
    in_sample_win_rate: Decimal
    out_of_sample_win_rate: Decimal
    in_sample_profit_factor: Decimal
    out_of_sample_profit_factor: Decimal
    requires_human_approval: bool
    approved: bool


class DashboardTpSlScenario(BaseModel):
    """Backtesting scenario comparing TP allocations and SL trailing."""

    scenario_name: str
    allocations: list[Decimal]
    sl_management_mode: str
    total_trades: int
    wins: int
    losses: int
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    tp3_hit_rate: Decimal
    sl_hit_rate: Decimal
    win_rate: Decimal
    net_r: Decimal
    profit_factor: Decimal
    average_r: Decimal


class DashboardEconomicEvent(BaseModel):
    """Economic event representation for the dashboard."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_key: str
    title: str
    country: str
    currency: str
    scheduled_at: datetime
    impact_level: str
    previous_raw: str | None
    forecast_raw: str | None
    actual_raw: str | None
    status: str
    gold_bias: str | None = None
    fundamental_score: int | None = None
    narrative: str | None = None


class DashboardFundamentalSentiment(BaseModel):
    """Current macroeconomic sentiment snapshot for Gold."""

    calculated_at: datetime
    current_bias: str
    net_score: int
    regime: str
    active_analyses_count: int
    real_yield_factor: Decimal | None = None
    dxy_momentum_factor: Decimal | None = None


class DashboardNewsRestriction(BaseModel):
    """Trading restriction and blackout record."""

    id: UUID
    event_title: str | None
    blackout_start: datetime
    blackout_end: datetime
    actual_resumed_at: datetime | None
    restriction_status: str
    extended_for_stability: bool
    exit_spread: Decimal | None
    reason: str


class DashboardNewsCorrelation(BaseModel):
    """Link between trading signals and fundamental context."""

    id: UUID
    signal_id: UUID
    technical_score: int
    fundamental_score: int
    news_risk_score: int
    alignment_status: str
    decision_override: str
    created_at: datetime
    notes: str | None = None


class DashboardNewsSummary(BaseModel):
    """Complete summary for the dashboard Economic News tab."""

    current_sentiment: DashboardFundamentalSentiment
    active_restrictions: list[DashboardNewsRestriction]
    upcoming_events: list[DashboardEconomicEvent]
    recent_events: list[DashboardEconomicEvent]
    is_trading_blocked: bool
    blocked_reason: str | None
    alignment_stats: dict[str, Any]


class DashboardComponentHealth(BaseModel):
    """Sanitized status of an operational subsystem."""

    name: str
    status: str
    detail: str
    details: dict[str, Any]


class DashboardSystemHealth(BaseModel):
    """Aggregated operational health across DB, MT5 data, AI, and Telegram."""

    overall_status: str
    checked_at: datetime
    components: list[DashboardComponentHealth]


def _verified_actual(trade: PerformanceTrade) -> bool:
    meta = trade.performance_metadata or {}
    return (
        meta.get("reconciliation_version") == RECONCILIATION_VERSION
        and meta.get("match_status") == "MATCHED"
        and bool(meta.get("deals"))
    )


def _display_trade_pnl(trade: PerformanceTrade) -> Decimal | None:
    if trade.source == "SIMULATED":
        if (trade.performance_metadata or {}).get(
            "engine_version"
        ) == SIMULATION_VERSION:
            return trade.realized_pnl
        return simulation_pnl_usd(trade.realized_r)
    if trade.source == "ACTUAL" and (
        not _verified_actual(trade)
        or (trade.performance_metadata or {}).get("currency") != "USD"
    ):
        return None
    return trade.realized_pnl


def _require_dashboard_token(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Require the backend-configured dashboard token for every read."""
    configured = get_settings().dashboard_read_token
    token_value = (
        configured.get_secret_value().strip() if configured is not None else ""
    )
    if (
        not token_value
        or authorization is None
        or not authorization.startswith("Bearer ")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="dashboard authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    provided_token = authorization[len("Bearer ") :]
    if not provided_token or not compare_digest(provided_token, token_value):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="dashboard authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _require_dashboard_admin(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    configured = get_settings().dashboard_admin_token
    if (
        configured is None
        or authorization is None
        or not compare_digest(
            authorization.encode(),
            f"Bearer {configured.get_secret_value().strip()}".encode(),
        )
    ):
        raise HTTPException(status_code=403, detail="dashboard administrator required")


class SimpleTTLCache:
    """Thread-safe in-memory cache with TTL for read-only dashboard endpoints."""

    def __init__(self, default_ttl_seconds: float = 20.0) -> None:
        self._default_ttl = default_ttl_seconds
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = Lock()

    def get(self, key: str) -> Any | None:
        with self._lock:
            if key not in self._cache:
                return None
            expiry, value = self._cache[key]
            if time.time() > expiry:
                del self._cache[key]
                return None
            return value

    def set(self, key: str, value: Any, ttl_seconds: float | None = None) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else self._default_ttl
        with self._lock:
            self._cache[key] = (time.time() + ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


_dashboard_cache = SimpleTTLCache(default_ttl_seconds=20.0)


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
    """Return sanitized signals with optional deduplication."""
    norm_status = status_filter.upper() if status_filter else "ALL"
    cache_key = f"signals:{limit}:{offset}:{norm_status}:{deduplicate}"
    cached = _dashboard_cache.get(cache_key)
    if cached is not None:
        return cast(DashboardSignalPage, cached)

    session = _dashboard_session()
    try:
        base_query = (
            select(Signal, Symbol, RiskAssessment)
            .join(Symbol, Signal.symbol_id == Symbol.id)
            .outerjoin(RiskAssessment, RiskAssessment.signal_id == Signal.id)
        )
        if norm_status != "ALL":
            base_query = base_query.where(Signal.status == norm_status)

        base_query = base_query.order_by(Signal.generated_at.desc())

        if deduplicate:
            # Deduplicate repeating signals within an hour and price cluster.
            all_rows = session.execute(base_query.limit(200)).all()
            deduped_rows = []
            seen_signatures: set[str] = set()

            for signal, symbol, risk in all_rows:
                round_entry = round(float(signal.entry_min), 1)
                time_bucket = signal.generated_at.strftime("%Y-%m-%d-%H")
                sig = (
                    f"{symbol.canonical_name}:{signal.direction}:"
                    f"{round_entry}:{time_bucket}"
                )
                if sig in seen_signatures:
                    continue
                seen_signatures.add(sig)
                deduped_rows.append((signal, symbol, risk))

            total_count = len(deduped_rows)
            page_rows = deduped_rows[offset : offset + limit]
        else:
            count_stmt = select(func.count(Signal.id))
            if norm_status != "ALL":
                count_stmt = count_stmt.where(Signal.status == norm_status)
            total_count = session.scalar(count_stmt) or 0
            if total_count == 0:
                page_rows = []
            else:
                page_rows = list(
                    session.execute(base_query.limit(limit).offset(offset)).all()
                )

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
                weighted_net_rr=(
                    (signal.performance_metadata or {}).get("risk_plan") or {}
                ).get("net_weighted_rr"),
                gross_weighted_r=(
                    (signal.performance_metadata or {}).get("risk_plan") or {}
                ).get("gross_weighted_r"),
                rr_basis=(
                    (signal.performance_metadata or {}).get("risk_plan") or {}
                ).get("rr_basis"),
                confidence=signal.confidence,
                risk_decision=risk.decision if risk is not None else None,
                generated_at=signal.generated_at,
                expires_at=signal.expires_at,
            )
            for signal, symbol, risk in page_rows
        ]
        res = DashboardSignalPage(
            items=items,
            total=total_count,
            limit=limit,
            offset=offset,
        )
        _dashboard_cache.set(cache_key, res, ttl_seconds=5.0)
        return res
    finally:
        session.close()


@router.get(
    "/performance",
    response_model=DashboardPerformance,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_performance(
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    source: Annotated[str, Query()] = "ALL",
    strategy: Annotated[str | None, Query()] = None,
    session_name: Annotated[str | None, Query(alias="session")] = None,
    direction: Annotated[str | None, Query()] = None,
    outcome: Annotated[str | None, Query()] = None,
    simulation_version: Annotated[str | None, Query()] = None,
) -> DashboardPerformance:
    """Return auditable performance aggregates with explicit filters."""
    cache_key = (
        f"perf:{days}:{source}:{strategy}:{session_name}:{direction}:{outcome}:"
        f"{simulation_version}"
    )
    cached = _dashboard_cache.get(cache_key)
    if cached is not None:
        return cast(DashboardPerformance, cached)

    session = _dashboard_session()
    try:
        source = source.upper()
        if source not in {"ACTUAL", "SIMULATED", "ALL"}:
            raise HTTPException(status_code=400, detail="invalid performance source")
        if simulation_version is not None and (
            source != "SIMULATED"
            or simulation_version not in {"legacy", SIMULATION_VERSION}
        ):
            raise HTTPException(
                status_code=400, detail="invalid simulation version filter"
            )
        cutoff = datetime.now(UTC) - timedelta(days=days)

        query = (
            select(PerformanceTrade, Signal)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(Signal.status != "REJECTED")
        )
        if source != "ALL":
            query = query.where(PerformanceTrade.source == source)
        version_expr = PerformanceTrade.performance_metadata[
            "engine_version"
        ].as_string()
        if simulation_version == SIMULATION_VERSION:
            query = query.where(version_expr == SIMULATION_VERSION)
        elif simulation_version == "legacy":
            query = query.where(version_expr.is_(None))
        if strategy:
            query = query.where(Signal.strategy_name == strategy)
        if session_name:
            query = query.where(Signal.trading_session == session_name)
        if direction:
            query = query.where(Signal.direction == direction.upper())
        if outcome:
            query = query.where(PerformanceTrade.outcome == outcome.upper())

        rows = session.execute(query).all()
        all_trades = [trade for trade, _ in rows]

        closed_trades = [
            t
            for t in all_trades
            if t.status == "CLOSED"
            and (t.source != "ACTUAL" or _verified_actual(t))
            and (
                t.closed_at is None
                or (
                    t.closed_at.replace(tzinfo=UTC)
                    if t.closed_at.tzinfo is None
                    else t.closed_at
                )
                >= cutoff
            )
        ]
        open_trades = sum(
            1
            for t in all_trades
            if t.status == "OPEN" and (t.source != "ACTUAL" or _verified_actual(t))
        )
        expired_signals = sum(1 for t in all_trades if t.status == "EXPIRED")
        total_closed = len(closed_trades)

        wins = sum(1 for t in closed_trades if t.outcome == "WIN")
        partial_wins = sum(1 for t in closed_trades if t.outcome == "PARTIAL_WIN")
        losses = sum(1 for t in closed_trades if t.outcome == "LOSS")
        break_even = sum(1 for t in closed_trades if t.outcome == "BREAK_EVEN")

        total_winning = wins + partial_wins
        win_rate = (
            Decimal(total_winning) / Decimal(total_closed) * Decimal("100")
            if total_closed
            else Decimal("0")
        )

        total_pnl = sum(
            (_display_trade_pnl(t) or Decimal("0") for t in closed_trades),
            Decimal("0"),
        )
        average_r = (
            sum(
                (t.realized_r for t in closed_trades if t.realized_r is not None),
                Decimal("0"),
            )
            / Decimal(total_closed)
            if total_closed
            else Decimal("0")
        )

        # TP hit rates across entered trades
        entered_trades = [
            t
            for t in all_trades
            if t.status in {"OPEN", "CLOSED"}
            and (t.source != "ACTUAL" or _verified_actual(t))
        ]
        total_entered = len(entered_trades)
        entered_ids = [t.id for t in entered_trades]
        exits_by_trade: dict[UUID, set[str]] = {}
        if entered_ids:
            exits = session.scalars(
                select(TradeExit).where(TradeExit.performance_trade_id.in_(entered_ids))
            ).all()
            for e in exits:
                exits_by_trade.setdefault(e.performance_trade_id, set()).add(e.target)

        tp1_count = sum(
            1 for tid in entered_ids if "TP1" in exits_by_trade.get(tid, set())
        )
        tp2_count = sum(
            1 for tid in entered_ids if "TP2" in exits_by_trade.get(tid, set())
        )
        planned_tp3 = {trade.id for trade, sig in rows if sig.take_profit_3 is not None}
        tp3_count = sum(
            1
            for tid in entered_ids
            if tid in planned_tp3 and "TP3" in exits_by_trade.get(tid, set())
        )
        sl_count = sum(
            1 for tid in entered_ids if "SL" in exits_by_trade.get(tid, set())
        )

        tp1_hit_rate = (
            (Decimal(tp1_count) / Decimal(total_entered) * Decimal("100"))
            if total_entered
            else Decimal("0")
        )
        tp2_hit_rate = (
            (Decimal(tp2_count) / Decimal(total_entered) * Decimal("100"))
            if total_entered
            else Decimal("0")
        )
        tp3_hit_rate = (
            (Decimal(tp3_count) / Decimal(total_entered) * Decimal("100"))
            if total_entered
            else Decimal("0")
        )
        sl_hit_rate = (
            (Decimal(sl_count) / Decimal(total_entered) * Decimal("100"))
            if total_entered
            else Decimal("0")
        )

        daily_data: dict[str, dict[str, Decimal | int]] = {}
        for t in closed_trades:
            if t.closed_at:
                day = t.closed_at.date().isoformat()
                point = daily_data.setdefault(
                    day, {"pnl": Decimal("0"), "wins": 0, "losses": 0}
                )
                pnl = _display_trade_pnl(t) or Decimal("0")
                point["pnl"] = point["pnl"] + pnl
                if t.outcome in ("WIN", "PARTIAL_WIN"):
                    point["wins"] = point["wins"] + 1
                elif t.outcome == "LOSS":
                    point["losses"] = point["losses"] + 1

        daily = [
            DashboardPerformancePoint(
                date=day,
                pnl=point["pnl"],
                wins=point["wins"],
                losses=point["losses"],
            )
            for day, point in sorted(daily_data.items())
        ]
        metrics = calculate_metrics(
            [
                MetricTrade(
                    t.outcome,
                    t.realized_r or Decimal("0"),
                    _display_trade_pnl(t),
                )
                for t in closed_trades
            ]
        )

        # Unique setups clustering (deduplicating concurrent repeat signals)
        unique_setups: list[dict[str, Any]] = []
        for t in sorted(
            closed_trades, key=lambda x: x.opened_at or datetime.min.replace(tzinfo=UTC)
        ):
            sig = next((s for trade_obj, s in rows if trade_obj.id == t.id), None)
            direction_str = sig.direction if sig else "UNKNOWN"
            matched_setup = False
            for us in unique_setups:
                time_diff = (
                    abs((t.opened_at - us["last_opened"]).total_seconds()) / 3600.0
                    if t.opened_at and us["last_opened"]
                    else 999.0
                )
                if us["direction"] == direction_str and time_diff <= 2.5:
                    us["trades"].append(t)
                    us["last_opened"] = max(us["last_opened"], t.opened_at)
                    matched_setup = True
                    break
            if not matched_setup and t.opened_at:
                unique_setups.append(
                    {
                        "direction": direction_str,
                        "first_opened": t.opened_at,
                        "last_opened": t.opened_at,
                        "trades": [t],
                    }
                )

        unique_count = len(unique_setups)
        unique_wins = sum(
            1
            for us in unique_setups
            if any(tr.outcome in ("WIN", "PARTIAL_WIN") for tr in us["trades"])
        )
        unique_win_rate = (
            (Decimal(unique_wins) / Decimal(unique_count) * Decimal("100")).quantize(
                Decimal("0.1")
            )
            if unique_count
            else Decimal("0")
        )
        unique_net_r = sum(
            (us["trades"][0].realized_r or Decimal("0") for us in unique_setups),
            Decimal("0"),
        ).quantize(Decimal("0.01"))

        simulation_versions: dict[str, int] = {}
        for trade in all_trades:
            if trade.source == "SIMULATED":
                version = (trade.performance_metadata or {}).get(
                    "engine_version"
                ) or "legacy"
                simulation_versions[version] = simulation_versions.get(version, 0) + 1
        res = DashboardPerformance(
            days=days,
            total_closed=total_closed,
            wins=total_winning,
            losses=losses,
            win_rate=win_rate,
            total_pnl=total_pnl,
            average_r_multiple=average_r,
            daily=daily,
            profit_factor=metrics["profit_factor"],
            maximum_drawdown_r=metrics["maximum_drawdown_r"],
            break_even=break_even,
            partial_wins=partial_wins,
            open_trades=open_trades,
            expired_signals=expired_signals,
            pending_signals=sum(t.status == "PENDING" for t in all_trades),
            ambiguous_trades=sum(t.status == "AMBIGUOUS" for t in all_trades),
            data_unavailable=sum(t.status == "DATA_UNAVAILABLE" for t in all_trades),
            unmatched_trades=sum(
                t.source == "ACTUAL" and not _verified_actual(t) for t in all_trades
            ),
            simulation_version=simulation_version,
            simulation_versions=simulation_versions,
            source=source,
            tp1_hit_rate=tp1_hit_rate,
            tp2_hit_rate=tp2_hit_rate,
            tp3_hit_rate=tp3_hit_rate,
            sl_hit_rate=sl_hit_rate,
            total_entered=total_entered,
            unique_setups_count=unique_count,
            unique_win_rate=unique_win_rate,
            unique_net_r=unique_net_r,
        )
        _dashboard_cache.set(cache_key, res, ttl_seconds=20.0)
        return res
    finally:
        session.close()


@router.get(
    "/performance/trades",
    response_model=list[DashboardTrade],
    dependencies=[Depends(_require_dashboard_token)],
)
def list_performance_trades(
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    source: Annotated[str, Query()] = "ALL",
    strategy: Annotated[str | None, Query()] = None,
    session_name: Annotated[str | None, Query(alias="session")] = None,
    direction: Annotated[str | None, Query()] = None,
    outcome: Annotated[str | None, Query()] = None,
    simulation_version: Annotated[str | None, Query()] = None,
) -> list[DashboardTrade]:
    """Return filtered actual/simulated trades with explicit TP and SL tracking."""
    source = source.upper()
    if source not in {"ACTUAL", "SIMULATED", "ALL"}:
        raise HTTPException(status_code=400, detail="invalid performance source")
    if simulation_version is not None and (
        source != "SIMULATED"
        or simulation_version not in {"legacy", SIMULATION_VERSION}
    ):
        raise HTTPException(status_code=400, detail="invalid simulation version filter")
    session = _dashboard_session()
    try:
        query = (
            select(PerformanceTrade, Signal)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(Signal.status != "REJECTED")
            .order_by(PerformanceTrade.closed_at.desc().nullslast())
            .limit(limit)
            .offset(offset)
        )
        if source != "ALL":
            query = query.where(PerformanceTrade.source == source)
        version_expr = PerformanceTrade.performance_metadata[
            "engine_version"
        ].as_string()
        if simulation_version == SIMULATION_VERSION:
            query = query.where(version_expr == SIMULATION_VERSION)
        elif simulation_version == "legacy":
            query = query.where(version_expr.is_(None))
        if strategy:
            query = query.where(Signal.strategy_name == strategy)
        if session_name:
            query = query.where(Signal.trading_session == session_name)
        if direction:
            query = query.where(Signal.direction == direction.upper())
        if outcome:
            query = query.where(PerformanceTrade.outcome == outcome.upper())

        trades_with_signals = session.execute(query).all()
        trade_ids = [t.id for t, _ in trades_with_signals]
        exits_by_trade: dict[UUID, set[str]] = {}
        if trade_ids:
            exits = session.scalars(
                select(TradeExit).where(TradeExit.performance_trade_id.in_(trade_ids))
            ).all()
            for e in exits:
                exits_by_trade.setdefault(e.performance_trade_id, set()).add(e.target)

        result: list[DashboardTrade] = []
        for trade, signal in trades_with_signals:
            entry = trade.entry_price
            tp1, tp2, tp3 = (
                signal.take_profit_1,
                signal.take_profit_2,
                signal.take_profit_3,
            )
            if tp1 is None and tp2 is None and tp3 is None:
                tp1 = signal.take_profit
            trade_meta = trade.performance_metadata or {}
            actual = trade.source == "ACTUAL"
            verified = actual and _verified_actual(trade)
            unmatched = actual and not verified
            trade_exits = exits_by_trade.get(trade.id, set())

            result.append(
                DashboardTrade(
                    id=trade.id,
                    signal_id=trade.signal_id,
                    source=trade.source,
                    simulation_version=(trade_meta.get("engine_version") or "legacy")
                    if trade.source == "SIMULATED"
                    else None,
                    pnl_source=trade_meta.get("pnl_source"),
                    partial_tp_allocations=(
                        (trade_meta.get("levels") or {}).get("partial_tp_allocations")
                        if trade_meta.get("engine_version") == SIMULATION_VERSION
                        and trade.status != "DATA_UNAVAILABLE"
                        else None
                    ),
                    status="UNMATCHED" if unmatched else trade.status,
                    outcome="UNMATCHED" if unmatched else trade.outcome,
                    reconciliation_status=("MATCHED" if verified else "UNMATCHED")
                    if actual
                    else None,
                    legacy_status=trade.status if unmatched else None,
                    pnl_currency=trade_meta.get("currency") if verified else None,
                    broker_deal_count=len(trade_meta.get("deals", []))
                    if verified
                    else None,
                    broker_net_pnl=trade.realized_pnl if verified else None,
                    strategy=signal.strategy_name,
                    session=signal.trading_session,
                    direction=signal.direction,
                    entry_price=None if unmatched else entry,
                    stop_loss=signal.stop_loss,
                    take_profit_1=tp1,
                    take_profit_2=tp2,
                    take_profit_3=tp3,
                    tp1_hit="UNVERIFIED"
                    if actual
                    else "HIT"
                    if "TP1" in trade_exits
                    else "NOT HIT",
                    tp2_hit="UNVERIFIED"
                    if actual
                    else "HIT"
                    if "TP2" in trade_exits
                    else "NOT HIT",
                    tp3_hit=(
                        "UNVERIFIED"
                        if actual
                        else "UNPLANNED"
                        if tp3 is None and "TP3" in trade_exits
                        else "NOT APPLICABLE"
                        if tp3 is None
                        else "HIT"
                        if "TP3" in trade_exits
                        else "NOT HIT"
                    ),
                    sl_hit="UNVERIFIED"
                    if actual
                    else "HIT"
                    if "SL" in trade_exits
                    else "NOT HIT",
                    realized_pnl=_display_trade_pnl(trade),
                    realized_r=None if unmatched else trade.realized_r,
                    opened_at=None if unmatched else trade.opened_at,
                    closed_at=None if unmatched else trade.closed_at,
                )
            )
        return result
    finally:
        session.close()


@router.get(
    "/performance/breakdown",
    response_model=list[DashboardBreakdown],
    dependencies=[Depends(_require_dashboard_token)],
)
def performance_breakdown(
    by: Annotated[str, Query()] = "strategy",
    group_by: Annotated[str | None, Query()] = None,
    source: Annotated[str, Query()] = "ALL",
) -> list[DashboardBreakdown]:
    """Return strategy or session aggregates from persisted performance trades."""
    target_by = (group_by or by).lower()
    if target_by not in {"strategy", "session"}:
        raise HTTPException(
            status_code=400, detail="breakdown must be strategy or session"
        )
    source = source.upper()
    if source not in {"ACTUAL", "SIMULATED", "ALL"}:
        raise HTTPException(status_code=400, detail="invalid performance source")

    cache_key = f"breakdown:{target_by}:{source}"
    cached = _dashboard_cache.get(cache_key)
    if cached is not None:
        return cast(list[DashboardBreakdown], cached)

    session = _dashboard_session()
    try:
        query = (
            select(PerformanceTrade, Signal)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(Signal.status != "REJECTED")
        )
        if source != "ALL":
            query = query.where(PerformanceTrade.source == source)
        rows = session.execute(query).all()
        grouped: dict[str, list[MetricTrade]] = {}
        for trade, signal in rows:
            if trade.source == "ACTUAL" and not _verified_actual(trade):
                continue
            key = (
                signal.strategy_name
                if target_by == "strategy"
                else signal.trading_session
            )
            if not key:
                continue
            grouped.setdefault(key, []).append(
                MetricTrade(
                    trade.outcome,
                    trade.realized_r or Decimal("0"),
                    _display_trade_pnl(trade),
                )
            )
        result = []
        for key, trades in sorted(grouped.items()):
            metrics = calculate_metrics(trades)
            result.append(
                DashboardBreakdown(
                    group=key,
                    total_trades=int(metrics["total_trades"]),
                    wins=int(metrics["wins"]),
                    losses=int(metrics["losses"]),
                    win_rate=metrics["win_rate"],
                    profit_factor=metrics["profit_factor"],
                    average_r=metrics["average_r"],
                )
            )
        _dashboard_cache.set(cache_key, result, ttl_seconds=20.0)
        return result
    finally:
        session.close()


@router.get(
    "/learning/loss-analysis",
    response_model=list[DashboardLossReport],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_loss_analysis(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DashboardLossReport]:
    """Return forensic investigation of historical losing trades (batched)."""
    cache_key = f"learning:loss-analysis:{limit}:{offset}"
    cached = _dashboard_cache.get(cache_key)
    if cached is not None:
        return cast(list[DashboardLossReport], cached)

    session = _dashboard_session()
    try:
        query = (
            select(PerformanceTrade, Signal, Symbol)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .join(Symbol, Signal.symbol_id == Symbol.id)
            .where(PerformanceTrade.outcome == "LOSS", Signal.status != "REJECTED")
            .order_by(PerformanceTrade.opened_at.desc())
            .limit(limit)
            .offset(offset)
        )
        losing_trades = session.execute(query).all()
        if not losing_trades:
            _dashboard_cache.set(cache_key, [], ttl_seconds=30.0)
            return []

        now_utc = datetime.now(UTC)
        symbol_ids = {signal.symbol_id for _, signal, _ in losing_trades}
        trade_windows = [
            (
                (trade.opened_at or now_utc) - timedelta(hours=8),
                trade.closed_at or now_utc,
            )
            for trade, _, _ in losing_trades
        ]
        min_start = min(start for start, _ in trade_windows)
        max_end = max(end for _, end in trade_windows)

        # Batch-load all relevant M15 candles in 1 query to avoid N+1 round-trips
        all_candles = session.scalars(
            select(MarketCandle)
            .where(
                MarketCandle.symbol_id.in_(symbol_ids),
                MarketCandle.timeframe == "M15",
                MarketCandle.open_time >= min_start,
                MarketCandle.open_time <= max_end,
            )
            .order_by(MarketCandle.open_time.asc())
        ).all()
        candles_by_symbol: dict[UUID, list[MarketCandle]] = {}
        for candle in all_candles:
            candles_by_symbol.setdefault(candle.symbol_id, []).append(candle)

        analyzer = ForensicLossAnalyzer()
        reports: list[DashboardLossReport] = []

        import pandas as pd

        for (trade, signal, symbol), (win_start, win_end) in zip(
            losing_trades, trade_windows, strict=True
        ):
            candles_q = [
                c
                for c in candles_by_symbol.get(signal.symbol_id, ())
                if win_start <= c.open_time <= win_end
            ]

            df = pd.DataFrame(
                [
                    {
                        "open": float(c.open),
                        "high": float(c.high),
                        "low": float(c.low),
                        "close": float(c.close),
                        "open_time": c.open_time,
                    }
                    for c in candles_q
                ]
            )
            if not df.empty:
                df.set_index("open_time", inplace=True)

            rep = analyzer.analyze_trade(
                trade_id=str(trade.id),
                signal_id=str(signal.id),
                symbol=symbol.canonical_name,
                direction=signal.direction,
                strategy_name=signal.strategy_name or "MULTI_STRATEGY",
                session_name=signal.trading_session or "UNKNOWN",
                opened_at=trade.opened_at or now_utc,
                closed_at=trade.closed_at or now_utc,
                entry_price=Decimal(str(signal.entry_min)),
                stop_loss=Decimal(str(signal.stop_loss)),
                realized_r=trade.realized_r or Decimal("-1.0"),
                m15_candles=df,
            )
            reports.append(
                DashboardLossReport(
                    trade_id=rep.trade_id,
                    signal_id=rep.signal_id,
                    symbol=rep.symbol,
                    direction=rep.direction,
                    strategy_name=rep.strategy_name,
                    session_name=rep.session_name,
                    opened_at=rep.opened_at,
                    closed_at=rep.closed_at,
                    entry_price=rep.entry_price,
                    stop_loss=rep.stop_loss,
                    mfe=rep.mfe,
                    mae=rep.mae,
                    realized_r=rep.realized_r,
                    sl_distance_points=rep.sl_distance_points,
                    atr_at_entry=rep.atr_at_entry,
                    sl_to_atr_ratio=rep.sl_to_atr_ratio,
                    primary_failure_factor=rep.primary_failure_factor,
                    contributing_factors=list(rep.contributing_factors),
                    evidence=rep.evidence,
                )
            )
        _dashboard_cache.set(cache_key, reports, ttl_seconds=30.0)
        return reports
    finally:
        session.close()


@router.get(
    "/learning/patterns",
    response_model=list[DashboardPattern],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_loss_patterns() -> list[DashboardPattern]:
    """Return statistically aggregated loss patterns with support criteria."""
    cached = _dashboard_cache.get("learning:patterns")
    if cached is not None:
        return cast(list[DashboardPattern], cached)

    loss_reports = get_loss_analysis()
    from app.learning.types import ForensicLossReport

    converted = [
        ForensicLossReport(
            trade_id=r.trade_id,
            signal_id=r.signal_id,
            symbol=r.symbol,
            direction=r.direction,
            strategy_name=r.strategy_name,
            session_name=r.session_name,
            opened_at=r.opened_at,
            closed_at=r.closed_at,
            entry_price=r.entry_price,
            stop_loss=r.stop_loss,
            mfe=r.mfe,
            mae=r.mae,
            realized_r=r.realized_r,
            sl_distance_points=r.sl_distance_points,
            atr_at_entry=r.atr_at_entry,
            sl_to_atr_ratio=r.sl_to_atr_ratio,
            primary_failure_factor=r.primary_failure_factor,
            contributing_factors=tuple(r.contributing_factors),
            evidence=r.evidence,
        )
        for r in loss_reports
    ]
    detector = PatternDetector()
    patterns = detector.detect_patterns(converted)
    res = [
        DashboardPattern(
            pattern_id=p.pattern_id,
            name=p.name,
            description=p.description,
            sample_support=p.sample_support,
            correlation_pct=p.correlation_pct,
            is_statistically_significant=p.is_statistically_significant,
            affected_strategies=list(p.affected_strategies),
            affected_sessions=list(p.affected_sessions),
            recommendation_summary=p.recommendation_summary,
        )
        for p in patterns
    ]
    _dashboard_cache.set("learning:patterns", res, ttl_seconds=30.0)
    return res


@router.get(
    "/learning/recommendations",
    response_model=list[DashboardRecommendation],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_recommendations() -> list[DashboardRecommendation]:
    """Return bounded strategy recommendations requiring human validation."""
    cached = _dashboard_cache.get("learning:recommendations")
    if cached is not None:
        return cast(list[DashboardRecommendation], cached)

    patterns = get_loss_patterns()
    from app.learning.types import DetectedPattern

    converted = [
        DetectedPattern(
            pattern_id=p.pattern_id,
            name=p.name,
            description=p.description,
            sample_support=p.sample_support,
            correlation_pct=p.correlation_pct,
            is_statistically_significant=p.is_statistically_significant,
            affected_strategies=tuple(p.affected_strategies),
            affected_sessions=tuple(p.affected_sessions),
            recommendation_summary=p.recommendation_summary,
        )
        for p in patterns
    ]
    advisor = ParameterAdvisor()
    in_wr = Decimal("0")
    in_pf = Decimal("0")
    out_wr = Decimal("0")
    out_pf = Decimal("0")
    session = _dashboard_session()
    try:
        closed_rows = session.scalars(
            select(PerformanceTrade)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(
                PerformanceTrade.status == "CLOSED",
                PerformanceTrade.realized_r.is_not(None),
                Signal.status != "REJECTED",
            )
            .order_by(PerformanceTrade.closed_at.asc())
        ).all()
        if closed_rows:
            split = max(1, int(len(closed_rows) * 0.7))
            in_sample = closed_rows[:split]
            out_sample = closed_rows[split:] or in_sample

            def _subset_wr_pf(
                rows: Sequence[PerformanceTrade],
            ) -> tuple[Decimal, Decimal]:
                rs = [Decimal(str(r.realized_r or 0)) for r in rows]
                wins = sum(1 for val in rs if val > 0)
                gross_win = sum((val for val in rs if val > 0), Decimal("0"))
                gross_loss = abs(sum((val for val in rs if val < 0), Decimal("0")))
                wr = (
                    Decimal(str(wins)) / Decimal(str(len(rs))) * Decimal("100")
                ).quantize(Decimal("0.1"))
                pf = (
                    (gross_win / gross_loss).quantize(Decimal("0.01"))
                    if gross_loss > 0
                    else Decimal("0")
                )
                return wr, pf

            in_wr, in_pf = _subset_wr_pf(in_sample)
            out_wr, out_pf = _subset_wr_pf(out_sample)
    finally:
        session.close()
    recs = advisor.generate_recommendations(
        converted,
        in_sample_baseline_wr=in_wr,
        in_sample_baseline_pf=in_pf,
        out_of_sample_baseline_wr=out_wr,
        out_of_sample_baseline_pf=out_pf,
    )
    res = [
        DashboardRecommendation(
            recommendation_id=r.recommendation_id,
            strategy_name=r.strategy_name,
            parameter_name=r.parameter_name,
            current_value=str(r.current_value),
            recommended_value=str(r.recommended_value),
            reasoning=r.reasoning,
            in_sample_win_rate=r.in_sample_win_rate,
            out_of_sample_win_rate=r.out_of_sample_win_rate,
            in_sample_profit_factor=r.in_sample_profit_factor,
            out_of_sample_profit_factor=r.out_of_sample_profit_factor,
            requires_human_approval=r.requires_human_approval,
            approved=r.approved,
        )
        for r in recs
    ]
    _dashboard_cache.set("learning:recommendations", res, ttl_seconds=30.0)
    return res


@router.get(
    "/learning/backtest-scenarios",
    response_model=list[DashboardTpSlScenario],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_backtest_scenarios() -> list[DashboardTpSlScenario]:
    """Return scenario backtest grid comparing TP allocations and Trailing Stop."""
    cached = _dashboard_cache.get("learning:backtest-scenarios")
    if cached is not None:
        return cast(list[DashboardTpSlScenario], cached)

    session = _dashboard_session()
    try:
        import pandas as pd

        query = (
            select(PerformanceTrade, Signal, Symbol)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .join(Symbol, Signal.symbol_id == Symbol.id)
            .where(
                Symbol.canonical_name == "XAUUSD",
                PerformanceTrade.status == "CLOSED",
                Signal.status != "REJECTED",
            )
        )
        trades = session.execute(query).all()
        trades_data = []
        for trade, signal, _symbol in trades:
            candles_q = (
                session.query(MarketCandle)
                .filter(
                    MarketCandle.symbol_id == signal.symbol_id,
                    MarketCandle.timeframe == "M15",
                    MarketCandle.open_time >= (trade.opened_at or datetime.now(UTC)),
                    MarketCandle.open_time
                    <= (trade.closed_at or datetime.now(UTC) + timedelta(hours=48)),
                )
                .order_by(MarketCandle.open_time.asc())
                .all()
            )

            df = pd.DataFrame(
                [
                    {
                        "open": float(c.open),
                        "high": float(c.high),
                        "low": float(c.low),
                        "close": float(c.close),
                        "open_time": c.open_time,
                    }
                    for c in candles_q
                ]
            )
            if not df.empty:
                df.set_index("open_time", inplace=True)

            sig_meta = signal.performance_metadata or {}
            atr_raw = sig_meta.get("atr_m15")
            if atr_raw is not None:
                atr_est = float(atr_raw)
            elif not df.empty:
                atr_est = float((df["high"] - df["low"]).mean())
            else:
                atr_est = float(abs(signal.entry_min - signal.stop_loss)) / 1.5
            trades_data.append(
                {
                    "direction": signal.direction,
                    "entry": float(signal.entry_min),
                    "stop_loss": float(signal.stop_loss),
                    "outcome": trade.outcome,
                    "atr": atr_est,
                    "candles": df,
                }
            )

        engine = TpSlBacktestEngine()
        scenarios = engine.run_scenarios(trades_data, {})
        res = [
            DashboardTpSlScenario(
                scenario_name=s.scenario_name,
                allocations=list(s.allocations),
                sl_management_mode=s.sl_management_mode,
                total_trades=s.total_trades,
                wins=s.wins,
                losses=s.losses,
                tp1_hit_rate=s.tp1_hit_rate,
                tp2_hit_rate=s.tp2_hit_rate,
                tp3_hit_rate=s.tp3_hit_rate,
                sl_hit_rate=s.sl_hit_rate,
                win_rate=s.win_rate,
                net_r=s.net_r,
                profit_factor=s.profit_factor,
                average_r=s.average_r,
            )
            for s in scenarios
        ]
        _dashboard_cache.set("learning:backtest-scenarios", res, ttl_seconds=60.0)
        return res
    finally:
        session.close()


@router.get(
    "/logs",
    response_model=list[DashboardLogEntry],
    dependencies=[Depends(_require_dashboard_token)],
)
def list_logs(
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[DashboardLogEntry]:
    """Return recent in-memory operational logs without account secrets."""
    settings = get_settings()
    return [
        DashboardLogEntry.model_validate(entry)
        for entry in get_recent_logs(limit, settings.log_file)
    ]


@router.get(
    "/optimization/tp-analytics",
    response_model=DashboardTpAnalyticsSummary,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_tp_analytics() -> DashboardTpAnalyticsSummary:
    """Return in-depth empirical Take Profit and post-TP1 reversal analytics."""
    cached = _dashboard_cache.get("opt:tp-analytics")
    if cached is not None:
        return cast(DashboardTpAnalyticsSummary, cached)

    session = _dashboard_session()
    try:
        optimizer = TakeProfitOptimizer()
        result = optimizer.analyze(session)
        res = DashboardTpAnalyticsSummary(
            total_trades=result.total_trades,
            tp1_hit_rate=result.tp1_hit_rate,
            tp2_hit_rate=result.tp2_hit_rate,
            tp3_hit_rate=result.tp3_hit_rate,
            sl_hit_rate=result.sl_hit_rate,
            reversal_rate_after_tp1=result.reversal_rate_after_tp1,
            average_mfe_r=result.average_mfe_r,
            average_mae_r=result.average_mae_r,
            mfe_distribution=result.mfe_distribution,
            by_strategy=result.by_strategy,
            by_session=result.by_session,
            reversal_insights=result.reversal_insights,
        )
        _dashboard_cache.set("opt:tp-analytics", res, ttl_seconds=30.0)
        return res
    finally:
        session.close()


@router.get(
    "/optimization/strategy-benchmark",
    response_model=list[DashboardStrategyBenchmark],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_strategy_benchmark() -> list[DashboardStrategyBenchmark]:
    """Return empirical strategy comparison across regimes and sessions."""
    cached = _dashboard_cache.get("opt:strategy-benchmark")
    if cached is not None:
        return cast(list[DashboardStrategyBenchmark], cached)

    session = _dashboard_session()
    try:
        optimizer = StrategyOptimizer()
        benchmarks = optimizer.compare(session)
        res = [
            DashboardStrategyBenchmark(
                strategy_name=b.strategy_name,
                total_trades=b.total_trades,
                wins=b.wins,
                losses=b.losses,
                win_rate=b.win_rate,
                realized_r=b.realized_r,
                average_r=b.average_r,
                profit_factor=b.profit_factor,
                tp1_hit_rate=b.tp1_hit_rate,
                tp2_hit_rate=b.tp2_hit_rate,
                best_session=b.best_session,
                worst_session=b.worst_session,
                optimal_regime=b.optimal_regime,
                recurrent_weakness=b.recurrent_weakness,
            )
            for b in benchmarks
        ]
        _dashboard_cache.set("opt:strategy-benchmark", res, ttl_seconds=30.0)
        return res
    finally:
        session.close()


@router.get(
    "/optimization/score-calibration",
    response_model=DashboardSignalQualityReport,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_score_calibration() -> DashboardSignalQualityReport:
    """Return score calibration curve, correlation, and risk rejection reasons."""
    cached = _dashboard_cache.get("opt:score-calibration")
    if cached is not None:
        return cast(DashboardSignalQualityReport, cached)

    session = _dashboard_session()
    try:
        scorer = SignalQualityScorer()
        report = scorer.evaluate(session)
        res = DashboardSignalQualityReport(
            buckets=[
                DashboardScoreCalibrationBucket(
                    score_range=b.score_range,
                    total_signals=b.total_signals,
                    win_rate=b.win_rate,
                    average_r=b.average_r,
                    profit_factor=b.profit_factor,
                )
                for b in report.buckets
            ],
            correlation_coefficient=report.correlation_coefficient,
            total_evaluated=report.total_evaluated,
            rejections_by_reason=report.rejections_by_reason,
            recommendation=report.recommendation,
        )
        _dashboard_cache.set("opt:score-calibration", res, ttl_seconds=30.0)
        return res
    finally:
        session.close()


@router.get(
    "/news/summary",
    response_model=DashboardNewsSummary,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_news_summary() -> DashboardNewsSummary:
    """Return aggregated economic news summary, Gold sentiment, and blackouts."""
    cached = _dashboard_cache.get("news:summary")
    if cached is not None:
        return cast(DashboardNewsSummary, cached)

    session = _dashboard_session()
    try:
        repo = EconomicEventRepository(session)
        now = datetime.now(UTC)

        # 1. Latest Sentiment
        db_sent = repo.get_latest_sentiment()
        if db_sent is not None:
            sentiment = DashboardFundamentalSentiment(
                calculated_at=db_sent.calculated_at,
                current_bias=db_sent.current_bias,
                net_score=db_sent.net_score,
                regime=db_sent.regime,
                active_analyses_count=int(
                    db_sent.sentiment_metadata.get("active_analyses_count", 0)
                ),
                real_yield_factor=db_sent.real_yield_factor,
                dxy_momentum_factor=db_sent.dxy_momentum_factor,
            )
        else:
            sentiment = DashboardFundamentalSentiment(
                calculated_at=now,
                current_bias="NEUTRAL GOLD",
                net_score=0,
                regime="BALANCED_MACRO_REGIME",
                active_analyses_count=0,
            )

        # 2. Active Restrictions
        db_restrictions = repo.get_active_restrictions(now)
        active_restrictions: list[DashboardNewsRestriction] = []
        is_blocked = False
        blocked_reason: str | None = None

        for r in db_restrictions:
            evt_title = None
            if r.event_id is not None:
                evt = session.get(EconomicEvent, r.event_id)
                evt_title = evt.title if evt else None
            active_restrictions.append(
                DashboardNewsRestriction(
                    id=r.id,
                    event_title=evt_title,
                    blackout_start=r.blackout_start,
                    blackout_end=r.blackout_end,
                    actual_resumed_at=r.actual_resumed_at,
                    restriction_status=r.restriction_status,
                    extended_for_stability=r.extended_for_stability,
                    exit_spread=r.exit_spread,
                    reason=r.reason,
                )
            )
            is_blocked = True
            blocked_reason = r.reason

        # 3. Upcoming Events (next 7 days)
        upcoming_db = repo.list_upcoming(now, window=timedelta(days=7))
        upcoming_items = [
            DashboardEconomicEvent(
                id=e.id,
                event_key=e.event_key,
                title=e.title,
                country=e.country,
                currency=e.currency,
                scheduled_at=e.scheduled_at,
                impact_level=e.impact_level,
                previous_raw=e.previous_raw,
                forecast_raw=e.forecast_raw,
                actual_raw=e.actual_raw,
                status=e.status,
            )
            for e in upcoming_db[:30]
        ]

        # 4. Recent Events (last 48 hours)
        recent_db = repo.list_in_range(now - timedelta(days=2), now)
        recent_items: list[DashboardEconomicEvent] = []
        for e in recent_db[-20:]:
            # Check if there is an impact analysis
            analysis = session.scalar(
                select(NewsImpactAnalysis)
                .where(NewsImpactAnalysis.event_id == e.id)
                .order_by(NewsImpactAnalysis.analyzed_at.desc())
                .limit(1)
            )
            recent_items.append(
                DashboardEconomicEvent(
                    id=e.id,
                    event_key=e.event_key,
                    title=e.title,
                    country=e.country,
                    currency=e.currency,
                    scheduled_at=e.scheduled_at,
                    impact_level=e.impact_level,
                    previous_raw=e.previous_raw,
                    forecast_raw=e.forecast_raw,
                    actual_raw=e.actual_raw,
                    status=e.status,
                    gold_bias=analysis.gold_bias if analysis else None,
                    fundamental_score=analysis.fundamental_score if analysis else None,
                    narrative=analysis.narrative if analysis else None,
                )
            )

        # 5. Alignment Statistics
        correlations = repo.list_signal_correlations(limit=100)
        total_corr = len(correlations)
        aligned_count = sum(1 for c in correlations if c.alignment_status == "ALIGNED")
        divergent_count = sum(
            1 for c in correlations if c.alignment_status == "DIVERGENT"
        )
        blocked_count = sum(
            1 for c in correlations if c.alignment_status == "BLOCKED_BY_NEWS"
        )
        neutral_count = sum(
            1 for c in correlations if c.alignment_status == "NEUTRAL_NEWS"
        )

        alignment_stats = {
            "total_correlated_signals": total_corr,
            "aligned_count": aligned_count,
            "divergent_count": divergent_count,
            "blocked_count": blocked_count,
            "neutral_count": neutral_count,
            "aligned_ratio_pct": round((aligned_count / total_corr * 100), 1)
            if total_corr > 0
            else 0,
            "blocked_ratio_pct": round((blocked_count / total_corr * 100), 1)
            if total_corr > 0
            else 0,
        }

        res = DashboardNewsSummary(
            current_sentiment=sentiment,
            active_restrictions=active_restrictions,
            upcoming_events=upcoming_items,
            recent_events=recent_items,
            is_trading_blocked=is_blocked,
            blocked_reason=blocked_reason,
            alignment_stats=alignment_stats,
        )
        _dashboard_cache.set("news:summary", res, ttl_seconds=15.0)
        return res
    finally:
        session.close()


@router.get(
    "/news/events",
    response_model=list[DashboardEconomicEvent],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_news_events(
    days: Annotated[int, Query(ge=1, le=14)] = 7,
    impact: Annotated[str | None, Query()] = None,
) -> list[DashboardEconomicEvent]:
    """Return upcoming economic calendar events with optional impact filtering."""
    cache_key = f"news:events:{days}:{impact.upper() if impact else 'ALL'}"
    cached = _dashboard_cache.get(cache_key)
    if cached is not None:
        return cast(list[DashboardEconomicEvent], cached)

    session = _dashboard_session()
    try:
        repo = EconomicEventRepository(session)
        now = datetime.now(UTC)
        impact_levels = (impact.upper(),) if impact else None
        db_events = repo.list_upcoming(
            now, window=timedelta(days=days), impact_levels=impact_levels
        )
        res = [
            DashboardEconomicEvent(
                id=e.id,
                event_key=e.event_key,
                title=e.title,
                country=e.country,
                currency=e.currency,
                scheduled_at=e.scheduled_at,
                impact_level=e.impact_level,
                previous_raw=e.previous_raw,
                forecast_raw=e.forecast_raw,
                actual_raw=e.actual_raw,
                status=e.status,
            )
            for e in db_events
        ]
        _dashboard_cache.set(cache_key, res, ttl_seconds=15.0)
        return res
    finally:
        session.close()


@router.get(
    "/news/restrictions",
    response_model=list[DashboardNewsRestriction],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_news_restrictions() -> list[DashboardNewsRestriction]:
    """Return active and recent blackout restrictions."""
    cached = _dashboard_cache.get("news:restrictions")
    if cached is not None:
        return cast(list[DashboardNewsRestriction], cached)

    session = _dashboard_session()
    try:
        repo = EconomicEventRepository(session)
        now = datetime.now(UTC)
        active = repo.get_active_restrictions(now)
        res = [
            DashboardNewsRestriction(
                id=r.id,
                event_title=None,
                blackout_start=r.blackout_start,
                blackout_end=r.blackout_end,
                actual_resumed_at=r.actual_resumed_at,
                restriction_status=r.restriction_status,
                extended_for_stability=r.extended_for_stability,
                exit_spread=r.exit_spread,
                reason=r.reason,
            )
            for r in active
        ]
        _dashboard_cache.set("news:restrictions", res, ttl_seconds=15.0)
        return res
    finally:
        session.close()


@router.get(
    "/news/correlations",
    response_model=list[DashboardNewsCorrelation],
    dependencies=[Depends(_require_dashboard_token)],
)
def get_news_correlations(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DashboardNewsCorrelation]:
    """Return historical links between trading signals and fundamental context."""
    session = _dashboard_session()
    try:
        repo = EconomicEventRepository(session)
        records = repo.list_signal_correlations(limit=limit)
        return [
            DashboardNewsCorrelation(
                id=c.id,
                signal_id=c.signal_id,
                technical_score=c.technical_score,
                fundamental_score=c.fundamental_score,
                news_risk_score=c.news_risk_score,
                alignment_status=c.alignment_status,
                decision_override=c.decision_override,
                created_at=c.created_at,
                notes=c.notes,
            )
            for c in records
        ]
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Telegram Notification Settings, Previews & Delivery History
# ---------------------------------------------------------------------------


class NotificationSettingsResponse(BaseModel):
    """Telegram notification preferences and live connection status."""

    enable_new_signal: bool
    enable_trade_live: bool
    enable_trade_progress: bool
    enable_trade_completed: bool
    enable_daily_report: bool
    enable_weekly_report: bool
    daily_report_time: str
    weekly_report_day: str
    weekly_report_time: str
    timezone: str
    language: str
    logo_path: str | None
    brand_name: str
    telegram_configured: bool
    chat_ids_count: int
    logo_available: bool


class NotificationSettingsUpdate(BaseModel):
    """Mutable Telegram notification preferences."""

    enable_new_signal: bool | None = None
    enable_trade_live: bool | None = None
    enable_trade_progress: bool | None = None
    enable_trade_completed: bool | None = None
    enable_daily_report: bool | None = None
    enable_weekly_report: bool | None = None
    daily_report_time: str | None = None
    weekly_report_day: str | None = None
    weekly_report_time: str | None = None
    timezone: str | None = None
    language: str | None = None
    logo_path: str | None = None
    brand_name: str | None = None


class NotificationTestResponse(BaseModel):
    """Outcome of a dashboard-triggered test notification."""

    sent: int
    failed: int
    preview_html: str


class NotificationReportPreviewResponse(BaseModel):
    """Rendered daily or weekly report preview alongside structured metrics."""

    kind: str
    html: str
    metrics: dict[str, Any]


class NotificationDeliveryItem(BaseModel):
    """One recorded Telegram delivery attempt."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_key: str
    event_type: str
    signal_id: UUID | None
    chat_id: str
    status: str
    attempts: int
    last_error: str | None
    payload_preview: str | None
    sent_at: datetime | None
    created_at: datetime


class NotificationHistoryResponse(BaseModel):
    """Delivery audit history and failure counters."""

    items: list[NotificationDeliveryItem]
    total: int
    failed_count: int


def _build_settings_response(
    pref: NotificationPreference,
) -> NotificationSettingsResponse:
    settings = get_settings()
    chat_ids = settings.telegram_chat_ids or settings.telegram_allowed_user_ids
    logo_candidate = pref.logo_path or settings.telegram_logo_path
    branding = TelegramBrandingService(
        logo_path=logo_candidate, brand_name=pref.brand_name
    )
    return NotificationSettingsResponse(
        enable_new_signal=pref.enable_new_signal,
        enable_trade_live=pref.enable_trade_live,
        enable_trade_progress=pref.enable_trade_progress,
        enable_trade_completed=pref.enable_trade_completed,
        enable_daily_report=pref.enable_daily_report,
        enable_weekly_report=pref.enable_weekly_report,
        daily_report_time=pref.daily_report_time,
        weekly_report_day=pref.weekly_report_day,
        weekly_report_time=pref.weekly_report_time,
        timezone=pref.timezone,
        language=pref.language,
        logo_path=pref.logo_path,
        brand_name=pref.brand_name,
        telegram_configured=bool(settings.telegram_bot_token is not None and chat_ids),
        chat_ids_count=len(chat_ids),
        logo_available=branding.logo_available,
    )


@router.get(
    "/notifications/settings",
    response_model=NotificationSettingsResponse,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_notification_settings() -> NotificationSettingsResponse:
    """Return current Telegram notification preferences and connection status."""
    session = _dashboard_session()
    try:
        pref = NotificationPreferenceRepository().get_or_default(session)
        return _build_settings_response(pref)
    finally:
        session.close()


@router.put(
    "/notifications/settings",
    response_model=NotificationSettingsResponse,
    dependencies=[Depends(_require_dashboard_admin)],
)
def update_notification_settings(
    payload: NotificationSettingsUpdate,
) -> NotificationSettingsResponse:
    """Update Telegram notification preferences."""
    session = _dashboard_session()
    try:
        pref = NotificationPreferenceRepository().get_or_create(session)
        for field_name, value in payload.model_dump(exclude_unset=True).items():
            setattr(pref, field_name, value)
        pref.updated_at = datetime.now(UTC)
        session.commit()
        _dashboard_cache.clear()
        return _build_settings_response(pref)
    finally:
        session.close()


@router.post(
    "/notifications/test",
    response_model=NotificationTestResponse,
    dependencies=[Depends(_require_dashboard_admin)],
)
def send_test_notification() -> NotificationTestResponse:
    """Send a branded test notification to all configured Telegram chats."""
    settings = get_settings()
    chat_ids = settings.telegram_chat_ids or settings.telegram_allowed_user_ids
    session = _dashboard_session()
    try:
        pref = NotificationPreferenceRepository().get_or_create(session)
        now = datetime.now(UTC)
        formatter = TelegramMessageFormatter(
            timezone_name=pref.timezone, language=pref.language
        )
        html_text = formatter.format_test_notification(now, brand_name=pref.brand_name)

        if settings.telegram_bot_token is None or not chat_ids:
            session.commit()
            return NotificationTestResponse(sent=0, failed=0, preview_html=html_text)

        sender = HttpTelegramSender(settings.telegram_bot_token)
        auth = TelegramAuthorization(set(chat_ids))
        branding = TelegramBrandingService(
            logo_path=pref.logo_path or settings.telegram_logo_path,
            brand_name=pref.brand_name,
        )
        manager = NotificationDeliveryManager(sender, auth, branding=branding)
        sent = 0
        failed = 0
        for chat_id in chat_ids:
            res = manager.deliver(
                session,
                NotificationTask(
                    event_key=f"test:{int(now.timestamp() * 1000)}:{chat_id}",
                    event_type="TEST",
                    chat_id=chat_id,
                    html_text=html_text,
                    include_logo=True,
                ),
                pref=pref,
                now=now,
            )
            if res == "SENT":
                sent += 1
            elif res == "FAILED":
                failed += 1
        session.commit()
        return NotificationTestResponse(
            sent=sent, failed=failed, preview_html=html_text
        )
    finally:
        session.close()


@router.get(
    "/notifications/reports/preview",
    response_model=NotificationReportPreviewResponse,
    dependencies=[Depends(_require_dashboard_token)],
)
def preview_notification_report(
    kind: Annotated[str, Query(pattern="^(daily|weekly)$")] = "daily",
) -> NotificationReportPreviewResponse:
    """Render a live preview of the daily or weekly report from DB history."""
    session = _dashboard_session()
    try:
        pref = NotificationPreferenceRepository().get_or_default(session)
        formatter = TelegramMessageFormatter(
            timezone_name=pref.timezone, language=pref.language
        )
        if kind == "weekly":
            report = WeeklyReportService().build_report(
                session, timezone_name=pref.timezone
            )
            html_text = formatter.format_weekly_report(report)
            metrics_dict = {
                "start_date": report.start_date.isoformat(),
                "end_date": report.end_date.isoformat(),
                "total_trades": report.total_trades,
                "winning_trades": report.winning_trades,
                "losing_trades": report.losing_trades,
                "break_even_trades": report.break_even_trades,
                "win_rate": str(report.win_rate),
                "net_pips": str(report.net_pips),
                "financial_pnl": str(report.financial_pnl),
            }
        else:
            report_d = DailyReportService().build_report(
                session, timezone_name=pref.timezone
            )
            html_text = formatter.format_daily_report(report_d)
            metrics_dict = {
                "report_date": report_d.report_date.isoformat(),
                "total_trades": report_d.total_trades,
                "winning_trades": report_d.winning_trades,
                "losing_trades": report_d.losing_trades,
                "break_even_trades": report_d.break_even_trades,
                "win_rate": str(report_d.win_rate),
                "net_pips": str(report_d.net_pips),
                "financial_pnl": str(report_d.financial_pnl),
            }
        session.commit()
        return NotificationReportPreviewResponse(
            kind=kind, html=html_text, metrics=metrics_dict
        )
    finally:
        session.close()


@router.get(
    "/notifications/history",
    response_model=NotificationHistoryResponse,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_notification_history(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> NotificationHistoryResponse:
    """Return recent Telegram delivery audit records and failed count."""
    session = _dashboard_session()
    try:
        query = select(NotificationDelivery)
        if status_filter:
            query = query.where(NotificationDelivery.status == status_filter.upper())
        items = session.scalars(
            query.order_by(NotificationDelivery.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        total = int(session.scalar(select(func.count(NotificationDelivery.id))) or 0)
        failed_count = int(
            session.scalar(
                select(func.count(NotificationDelivery.id)).where(
                    NotificationDelivery.status == "FAILED"
                )
            )
            or 0
        )
        return NotificationHistoryResponse(
            items=[NotificationDeliveryItem.model_validate(item) for item in items],
            total=total,
            failed_count=failed_count,
        )
    finally:
        session.close()


@router.get(
    "/system/health",
    response_model=DashboardSystemHealth,
    dependencies=[Depends(_require_dashboard_token)],
)
def get_system_health() -> DashboardSystemHealth:
    """Return operational health across DB, MT5 market data, AI, and Telegram."""
    cached = _dashboard_cache.get("system:health")
    if cached is not None:
        return cast(DashboardSystemHealth, cached)

    session = _dashboard_session()
    try:
        snapshot = OperationalStatusService().evaluate(session)
        res = DashboardSystemHealth(
            overall_status=snapshot.overall_status,
            checked_at=snapshot.checked_at,
            components=[
                DashboardComponentHealth(
                    name=c.name,
                    status=c.status,
                    detail=c.detail,
                    details=c.details,
                )
                for c in snapshot.components
            ],
        )
        _dashboard_cache.set("system:health", res, ttl_seconds=10.0)
        return res
    finally:
        session.close()
