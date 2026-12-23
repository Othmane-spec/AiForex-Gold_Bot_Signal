"""Supervised process entry point for scheduled MT5 market-data collection."""

import logging
import signal
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Event
from time import monotonic
from typing import Any, Protocol, runtime_checkable

from app.ai.audit_service import AIAuditService
from app.ai.base_provider import BaseAIProvider
from app.ai.consensus_engine import ConsensusEngine
from app.ai.consensus_persistence import ConsensusPersistenceService
from app.ai.fallback_manager import FallbackManager
from app.ai.nvidia_provider import NvidiaProvider
from app.ai.orchestrator import AIOrchestrator
from app.ai.providers import ClaudeClient, GeminiClient, GPTClient
from app.analysis.indicators import EMA200_WARMUP_BARS
from app.config import Settings, get_settings
from app.database.repositories import (
    EconomicEventRepository,
    SignalRepository,
    StrategyRepository,
    SymbolRepository,
)
from app.database.session import session_scope
from app.logging_config import configure_logging
from app.market_data.candle_collector import CandleCollector, timeframe_interval
from app.market_data.collection_service import (
    FreshnessMonitor,
    MarketDataCollectionService,
)
from app.market_data.data_validator import DataValidator
from app.market_data.decision_quality import (
    expected_open,
    validate_decision_frames,
    validate_ema200_history,
)
from app.market_data.errors import MarketDataError
from app.market_data.mt5_connector import MetaTrader5Connector, MT5Gateway
from app.market_data.repository import MarketDataRepository
from app.market_data.scheduler import MarketDataScheduler
from app.market_data.symbol_mapper import SymbolMapper
from app.monitoring.alerts import Alert, AlertService
from app.monitoring.metrics import TradingMetrics
from app.news.calendar_sync import CalendarSyncManager
from app.performance.mt5_sync import configured_deal_clock, sync_closed_mt5_trades
from app.performance.simulation import evaluate_expired_signals
from app.pipeline.signal_worker import (
    SignalGenerationWorker,
    WorkerEvaluationRequest,
    WorkerEvaluationResult,
)
from app.risk.risk_engine import RiskEngine
from app.risk.state_tracker import (
    compute_portfolio_risk_snapshot,
    lock_risk_reservations,
)
from app.signals.repository import expire_due_signals
from app.strategies.breakout_retest import BreakoutRetestStrategy
from app.strategies.ema_pullback import EMAPullbackStrategy
from app.strategies.liquidity_sweep_mss import LiquiditySweepMSSStrategy
from app.strategies.multi_strategy_engine import MultiStrategyEngine
from app.strategies.strategy_engine import StrategyEngine
from app.strategies.strategy_registry import StrategyRegistry
from app.strategies.trend_pullback import TrendPullbackStrategy
from app.telegram.authorization import TelegramAuthorization
from app.telegram.branding import TelegramBrandingService
from app.telegram.delivery import NotificationDeliveryManager
from app.telegram.formatter import TelegramMessageFormatter
from app.telegram.lifecycle_notifier import TradeLifecycleNotifier
from app.telegram.notifications import (
    HttpTelegramSender,
    SignalNotificationService,
)
from app.telegram.reports import NotificationScheduler

logger = logging.getLogger(__name__)


@runtime_checkable
class ShutdownGateway(Protocol):
    """Optional gateway shutdown contract used by the process entry point."""

    def shutdown(self) -> None:
        """Close the broker terminal connection."""


class LoggingAlertSink:
    """Write alerts to the supervised process log."""

    def send(self, alert: Alert) -> None:
        level = logging.CRITICAL if alert.severity == "CRITICAL" else logging.ERROR
        logger.log(level, "[%s] %s: %s", alert.severity, alert.component, alert.message)


class MarketDataProcess:
    """Own scheduler, broker adapter, and per-job database transactions."""

    def __init__(
        self,
        gateway: MT5Gateway,
        mappings: Mapping[str, str],
        database_url: str,
        *,
        lookback_candles: int = 200,
        poll_seconds: float = 1.0,
        news_status: str = "UNAVAILABLE",
        alerts: AlertService | None = None,
        metrics: TradingMetrics | None = None,
        signal_worker: SignalGenerationWorker | None = None,
        calendar_sync: CalendarSyncManager | None = None,
        lifecycle_notifier: TradeLifecycleNotifier | None = None,
        notification_scheduler: NotificationScheduler | None = None,
    ) -> None:
        if lookback_candles < 2:
            raise ValueError("lookback_candles must be at least 2")
        self._gateway = gateway
        self._mapper = SymbolMapper(mappings)
        self._database_url = database_url
        self._lookback_candles = lookback_candles
        self._news_status = news_status.strip().upper()
        self._alerts = alerts
        self._metrics = metrics
        self._signal_worker = signal_worker
        self._calendar_sync = calendar_sync
        self._lifecycle_notifier = lifecycle_notifier
        self._notification_scheduler = notification_scheduler
        self._last_calendar_sync: datetime | None = None
        self._last_lifecycle_check: datetime | None = None
        self._candle_retry_at: datetime | None = None
        self._pending_candles: dict[str, set[str]] = {}
        self._analysis_boundary: datetime | None = None
        self._verified_h1_open: datetime | None = None
        self._scheduler = MarketDataScheduler(
            {
                "M15": lambda: self._run_timeframe("M15"),
                "H1": lambda: self._run_timeframe("H1"),
            },
            alerts=alerts,
            poll_seconds=poll_seconds,
            on_tick=self._on_scheduler_tick,
        )

    def _on_scheduler_tick(self, now: datetime) -> None:
        """Poll live market ticks every 30s for real-time TRADE_LIVE notifications."""
        self._retry_candle_collection(now)
        if self._lifecycle_notifier is None:
            return
        if (
            self._last_lifecycle_check is not None
            and (now - self._last_lifecycle_check).total_seconds() < 30
        ):
            return
        self._last_lifecycle_check = now
        try:
            with session_scope(self._database_url) as session:
                if self._signal_worker is not None:
                    self._signal_worker.retry_failed_notifications(session, now)
                sent_lifecycle = self._lifecycle_notifier.process_pending(
                    session,
                    quotes=self._lifecycle_quotes(now),
                    now=now,
                )
                if sent_lifecycle:
                    logger.info(
                        "dispatched %d live trade lifecycle Telegram notifications",
                        sent_lifecycle,
                    )
        except Exception:
            logger.exception("live lifecycle notification tick check failed")

    def _lifecycle_quotes(
        self, now: datetime
    ) -> dict[str, tuple[Decimal, Decimal, Decimal]]:
        settings = get_settings()
        quotes = {}
        for symbol, broker_symbol in self._mapper.all_mappings().items():
            try:
                tick = self._gateway.get_tick(broker_symbol)
                DataValidator(settings.market_data_max_tick_age_seconds).validate_tick(
                    tick, now=now
                )
                spec = self._gateway.get_symbol_specification(broker_symbol)
                quotes[symbol] = (
                    Decimal(str(tick.bid)),
                    Decimal(str(tick.ask)),
                    spec.tick_size
                    * settings.activation_tolerance_ticks.get(symbol, Decimal("0")),
                )
            except MarketDataError:
                logger.debug("No lifecycle quote available for %s", symbol)
        return quotes

    def _run_timeframe(self, timeframe: str) -> None:
        if self._signal_worker is None or timeframe != "M15":
            current = datetime.now(UTC)
            self.collect_timeframe(timeframe, now=current)
            if timeframe == "H1":
                self._verified_h1_open = expected_open(current, "H1")
            if timeframe == "M15":
                current = datetime.now(UTC)
                self._refresh_performance(current)
                self._run_secondary_jobs(current)
            return
        current = datetime.now(UTC)
        self._analysis_boundary = current.replace(
            minute=current.minute // 15 * 15, second=0, microsecond=0
        )
        self._pending_candles.clear()
        self._candle_retry_at = current + timedelta(seconds=20)
        try:
            if self._verified_h1_open != expected_open(current, "H1"):
                self.collect_timeframe("H1", now=current)
                self._verified_h1_open = expected_open(current, "H1")
            self.collect_timeframe(timeframe, now=current)
        except MarketDataError:
            for symbol in self._mapper.all_mappings():
                self._pending_candles[symbol] = {"M15", "H1"}
            raise
        self._refresh_performance(current)
        self._evaluate_pending_boundary(datetime.now(UTC))
        if not self._pending_candles:
            self._run_secondary_jobs(current)

    def _evaluate_pending_boundary(
        self, now: datetime, symbols: set[str] | None = None
    ) -> None:
        try:
            self.evaluate_signals(now=now, symbols=symbols)
        except Exception:
            logger.exception("signal evaluation unavailable; retry within boundary SLA")
            for symbol in symbols or set(self._mapper.all_mappings()):
                self._pending_candles[symbol] = {"H1", "M15"}

    def _retry_candle_collection(self, now: datetime) -> None:
        started = monotonic()
        boundary = self._analysis_boundary
        if boundary is None or not self._pending_candles:
            return
        if now >= boundary + timedelta(
            seconds=get_settings().market_data_decision_window_seconds
        ):
            logger.warning("Candle retry window closed for %s", boundary)
            self._pending_candles.clear()
            return
        if self._candle_retry_at is not None and now < self._candle_retry_at:
            return
        self._candle_retry_at = now + timedelta(seconds=20)
        missing = set().union(*self._pending_candles.values())
        for timeframe in ("H1", "M15"):
            if timeframe not in missing:
                continue
            try:
                self.collect_timeframe(timeframe, now=now)
                if timeframe == "H1":
                    self._verified_h1_open = expected_open(now, "H1")
            except MarketDataError:
                logger.warning("Retry could not collect %s", timeframe)
                # Never fall back to a stored snapshot after a failed re-read.
                return
        self._refresh_performance(now)
        evaluation_time = now + timedelta(seconds=monotonic() - started)
        self._evaluate_pending_boundary(
            evaluation_time, symbols=set(self._pending_candles)
        )
        if not self._pending_candles:
            self._run_secondary_jobs(now)

    def evaluate_signals(
        self, *, now: datetime | None = None, symbols: set[str] | None = None
    ) -> list[WorkerEvaluationResult]:
        """Evaluate deterministic strategy, AI consensus, and risk for all symbols."""
        if self._signal_worker is None:
            return []
        current = now or datetime.now(UTC).replace(microsecond=0)
        started = monotonic()
        current_settings = get_settings()
        boundary = expected_open(current, "M15") + timedelta(minutes=15)
        deadline = boundary + timedelta(
            seconds=current_settings.market_data_decision_window_seconds
        )
        if current >= deadline:
            logger.warning("decision window expired for %s", boundary)
            return []
        results: list[WorkerEvaluationResult] = []

        with session_scope(self._database_url) as session:
            if not lock_risk_reservations(session):
                logger.warning("signal budget already reserved by another worker")
                return []
            strategy_repo = StrategyRepository(session)
            # Prioritize MULTI_STRATEGY so all 3 core strategies run simultaneously
            multi_strat = strategy_repo.get_version(
                MultiStrategyEngine.name, MultiStrategyEngine.version
            )
            if multi_strat is None:
                multi_strat = strategy_repo.create(
                    MultiStrategyEngine.name,
                    MultiStrategyEngine.version,
                    {},
                    active=True,
                )
            elif not multi_strat.active:
                multi_strat.active = True
                session.flush()

            strategy = multi_strat
            repo = MarketDataRepository(session)

            for canonical_symbol in self._mapper.all_mappings():
                if symbols is not None and canonical_symbol not in symbols:
                    continue
                broker_symbol = self._mapper.resolve(canonical_symbol)
                symbol_record = repo.get_symbol(canonical_symbol)
                if symbol_record is None:
                    continue

                m15_df = repo.get_candles_dataframe(symbol_record.id, "M15", limit=250)
                h1_df = repo.get_candles_dataframe(symbol_record.id, "H1", limit=250)
                if (
                    self._analysis_boundary is not None
                    and self._analysis_boundary != boundary
                ):
                    continue
                if boundary is not None:
                    h1_boundary = boundary.replace(minute=0)
                    expected = {
                        "H1": h1_boundary - timedelta(hours=1),
                        "M15": boundary - timedelta(minutes=15),
                    }
                    missing = {
                        timeframe
                        for timeframe, frame in (("H1", h1_df), ("M15", m15_df))
                        if frame.empty or frame.index[-1] != expected[timeframe]
                    }
                    if missing:
                        self._pending_candles[canonical_symbol] = missing
                        logger.info(
                            "Waiting for %s candles: %s", canonical_symbol, missing
                        )
                        continue
                if len(m15_df) < 200 or len(h1_df) < 200:
                    logger.warning(
                        "skipping signal evaluation for %s: "
                        "insufficient candles for EMA200 (m15=%d, h1=%d)",
                        canonical_symbol,
                        len(m15_df),
                        len(h1_df),
                    )
                    continue

                try:
                    validate_decision_frames(canonical_symbol, h1_df, m15_df, current)
                except MarketDataError as exc:
                    logger.warning(
                        "market data rejected for %s: %s", canonical_symbol, exc
                    )
                    self._pending_candles[canonical_symbol] = {"H1", "M15"}
                    continue
                h1_ema200_history = None
                m15_ema200_history = None
                if canonical_symbol == "XAUUSD":
                    try:
                        warm_h1 = repo.get_candles_dataframe(
                            symbol_record.id, "H1", limit=EMA200_WARMUP_BARS
                        )
                        warm_m15 = repo.get_candles_dataframe(
                            symbol_record.id, "M15", limit=EMA200_WARMUP_BARS
                        )
                        validate_ema200_history(
                            canonical_symbol,
                            warm_h1,
                            warm_m15,
                            current,
                            current_settings.market_data_ema200_qualified_since_utc,
                        )
                        # Reject concurrent changes; preserve 250-bar strategy frames.
                        if not warm_h1.tail(250).equals(h1_df) or not warm_m15.tail(
                            250
                        ).equals(m15_df):
                            raise MarketDataError(
                                "EMA200 and decision snapshots differ"
                            )
                        h1_ema200_history = warm_h1["close"]
                        m15_ema200_history = warm_m15["close"]
                    except MarketDataError as exc:
                        logger.warning(
                            "EMA200 decision blocked for %s: %s", canonical_symbol, exc
                        )
                        self._pending_candles.pop(canonical_symbol, None)
                        continue
                self._pending_candles.pop(canonical_symbol, None)

                try:
                    tick = self._gateway.get_tick(broker_symbol)
                    DataValidator(
                        current_settings.market_data_max_tick_age_seconds
                    ).validate_tick(
                        tick, now=current + timedelta(seconds=monotonic() - started)
                    )
                    spec = self._gateway.get_symbol_specification(broker_symbol)
                    acct = self._gateway.get_account_snapshot()
                except Exception as exc:
                    logger.warning(
                        "failed to fetch live tick/spec for %s: %s",
                        broker_symbol,
                        exc,
                    )
                    continue

                # Deduplication: skip if an active VALIDATED signal is already open
                # for this symbol and has not reached its SL, TP, or expired.
                d_bid = Decimal(str(tick.bid))
                d_ask = Decimal(str(tick.ask))
                signal_repo = SignalRepository(session)
                recent_signals = signal_repo.list_recent(limit=25)
                active_signals = [
                    s
                    for s in recent_signals
                    if s.symbol_id == symbol_record.id
                    and s.status
                    in {"VALIDATED", "SENT", "ACCEPTED", "EXECUTION_CONFIRMED"}
                    and s.expires_at > current
                    and not (
                        (
                            s.direction == "SELL"
                            and (d_ask >= s.stop_loss or d_bid <= s.take_profit)
                        )
                        or (
                            s.direction == "BUY"
                            and (d_bid <= s.stop_loss or d_ask >= s.take_profit)
                        )
                    )
                ]
                if active_signals:
                    logger.info(
                        "skipping signal evaluation for %s: active signal %s "
                        "(%s) already active until %s",
                        canonical_symbol,
                        active_signals[0].id,
                        active_signals[0].direction,
                        active_signals[0].expires_at.strftime("%H:%M:%S UTC"),
                    )
                    continue

                candle_time_str = m15_df.index[-1].isoformat()
                candle_idempotency_key = (
                    f"{canonical_symbol}-{strategy.name}-{candle_time_str}"
                )
                if (
                    signal_repo.get_by_idempotency_key(candle_idempotency_key)
                    is not None
                ):
                    logger.debug(
                        "skipping signal evaluation for %s: "
                        "candle %s already processed",
                        canonical_symbol,
                        candle_time_str,
                    )
                    continue

                # Evaluate dynamic economic news risk for XAU/USD
                eval_news_status = self._news_status
                news_risk_info = None
                if self._calendar_sync is not None:
                    eval_news_status = "UNAVAILABLE"
                    try:
                        sync_interval = (
                            timedelta(minutes=30)
                            if self._calendar_sync.has_fresh_data(current)
                            else timedelta(minutes=5)
                        )
                        if (
                            self._last_calendar_sync is None
                            or (current - self._last_calendar_sync) >= sync_interval
                        ):
                            self._calendar_sync.sync(session, now=current)
                            self._last_calendar_sync = current

                        if not self._calendar_sync.has_fresh_data(current):
                            logger.warning(
                                "%s news status UNAVAILABLE: economic calendar",
                                canonical_symbol,
                            )
                        else:
                            news_risk_info = self._calendar_sync.get_risk_assessment(
                                current,
                                current_spread=d_ask - d_bid,
                                m15_df=m15_df,
                                session=session,
                            )
                            blackout = (
                                not news_risk_info.can_trade
                                or news_risk_info.is_blackout
                            )
                            eval_news_status = "BLACKOUT" if blackout else "CLEAR"
                            if blackout:
                                logger.info(
                                    "%s blackout active: %s",
                                    canonical_symbol,
                                    "; ".join(news_risk_info.reasons),
                                )
                    except Exception as err:
                        logger.warning("Error evaluating dynamic news risk: %s", err)

                decision_time = current + timedelta(seconds=monotonic() - started)
                try:
                    if decision_time >= deadline:
                        raise MarketDataError("decision SLA exceeded")
                    DataValidator(
                        current_settings.market_data_max_tick_age_seconds
                    ).validate_tick(tick, now=decision_time)
                except MarketDataError as exc:
                    logger.warning(
                        "market decision blocked for %s: %s", canonical_symbol, exc
                    )
                    continue
                prices_are_stale = False

                equity_dec = Decimal(str(acct.equity))
                balance_dec = Decimal(str(acct.balance))
                account_reference = None
                if (
                    acct.account_key
                    and acct.open_positions == 0
                    and acct.pending_orders == 0
                ):
                    try:
                        account_reference = self._gateway.get_flat_demo_day_reference(
                            acct.account_key
                        )
                    except (
                        MarketDataError,
                        AttributeError,
                        ValueError,
                        ArithmeticError,
                    ):
                        logger.warning(
                            "flat demo account reference could not be qualified"
                        )
                decision_clock = current + timedelta(seconds=monotonic() - started)
                portfolio = compute_portfolio_risk_snapshot(
                    session,
                    account_equity=equity_dec,
                    account_balance=balance_dec,
                    broker_open_positions=acct.open_positions,
                    risk_per_trade=current_settings.risk_per_trade,
                    max_daily_drawdown=current_settings.max_daily_drawdown,
                    max_consecutive_losses=current_settings.max_consecutive_losses,
                    cooldown_duration_minutes=current_settings.risk_cooldown_minutes,
                    account_key=acct.account_key,
                    currency=acct.currency,
                    pending_orders=acct.pending_orders,
                    require_qualified_account=True,
                    broker_reference=account_reference,
                    now=decision_clock,
                )
                risk_reasons = list(portfolio.reasons)
                if acct.currency != "USD":
                    risk_reasons.append(
                        "commission assumption not qualified in account currency"
                    )
                decision_clock = current + timedelta(seconds=monotonic() - started)
                for observed in (acct.captured_at, spec.captured_at):
                    if (
                        observed is None
                        or observed.tzinfo is None
                        or not -2 <= (decision_clock - observed).total_seconds() <= 120
                    ):
                        risk_reasons.append(
                            "account or broker specification snapshot stale/unqualified"
                        )
                        break

                def broker_estimate(
                    direction: str,
                    volume: Decimal,
                    entry: Decimal,
                    stop: Decimal,
                    *,
                    symbol: str = broker_symbol,
                    account: str | None = acct.account_key,
                ) -> tuple[Decimal, Decimal]:
                    if account is None:
                        raise MarketDataError("account identity unavailable")
                    return self._gateway.estimate_position_risk(
                        symbol, account, direction, volume, entry, stop
                    )

                latest_sent = None
                if self._calendar_sync is not None:
                    try:
                        latest_sent = EconomicEventRepository(
                            session
                        ).get_latest_sentiment()
                    except Exception:
                        latest_sent = None
                news_ctx: dict[str, Any] = {
                    "status": eval_news_status,
                    "risk_score": (
                        news_risk_info.risk_score if news_risk_info else None
                    ),
                    "is_blackout": (
                        news_risk_info.is_blackout if news_risk_info else None
                    ),
                    "reasons": (list(news_risk_info.reasons) if news_risk_info else []),
                    "sentiment_bias": (
                        latest_sent.current_bias if latest_sent else None
                    ),
                    "sentiment_score": (latest_sent.net_score if latest_sent else None),
                }

                request = WorkerEvaluationRequest(
                    symbol=canonical_symbol,
                    symbol_id=symbol_record.id,
                    strategy_id=strategy.id,
                    strategy_name=strategy.name,
                    h1=h1_df,
                    m15=m15_df,
                    bid=d_bid,
                    ask=d_ask,
                    max_spread=spec.tick_size
                    * current_settings.max_spread_ticks.get(
                        canonical_symbol, Decimal("60")
                    ),
                    min_risk_reward=current_settings.min_risk_reward,
                    news_status=eval_news_status,
                    account_equity=equity_dec,
                    risk_per_trade=current_settings.risk_per_trade,
                    max_risk_per_trade=current_settings.max_risk_per_trade,
                    simultaneous_trades=portfolio.simultaneous_trades,
                    max_simultaneous_trades=current_settings.max_simultaneous_trades,
                    daily_drawdown=portfolio.daily_drawdown,
                    max_daily_drawdown=current_settings.max_daily_drawdown,
                    symbol_specification=spec,
                    prices_are_stale=prices_are_stale,
                    idempotency_key=candle_idempotency_key,
                    generated_at=current,
                    expires_at=current
                    + timedelta(minutes=current_settings.signal_expiry_minutes),
                    daily_risk_allocated=portfolio.daily_risk_allocated,
                    consecutive_losses=portfolio.consecutive_losses,
                    cooldown_active=portfolio.cooldown_active,
                    rr_basis=current_settings.risk_rr_basis,
                    account_currency=acct.currency,
                    currency_digits=acct.currency_digits,
                    margin_free=acct.margin_free,
                    broker_estimate=broker_estimate,
                    require_broker_checks=True,
                    portfolio_reasons=tuple(risk_reasons),
                    max_daily_risk_budget=current_settings.max_daily_risk_budget,
                    max_consecutive_losses=current_settings.max_consecutive_losses,
                    commission_per_lot=current_settings.risk_commission_per_lot,
                    risk_account_key=acct.account_key,
                    portfolio_basis=portfolio.basis,
                    slippage=current_settings.risk_slippage_points,
                    include_spread_in_sizing=True,
                    news_context=news_ctx,
                    h1_ema200_history=h1_ema200_history,
                    m15_ema200_history=m15_ema200_history,
                )
                try:
                    eval_started = monotonic()
                    decision_time = current + timedelta(seconds=eval_started - started)
                    if decision_time >= deadline:
                        raise MarketDataError("decision SLA exceeded before worker")
                    DataValidator(
                        current_settings.market_data_max_tick_age_seconds
                    ).validate_tick(tick, now=decision_time)
                    res = self._signal_worker.process(request, session)
                    if self._metrics is not None:
                        self._metrics.job_duration_seconds.labels(
                            job="signal_evaluation"
                        ).observe(monotonic() - eval_started)
                    logger.info(
                        "signal evaluation for %s: status=%s reason=%s",
                        canonical_symbol,
                        res.status,
                        res.reason,
                    )
                    if res.signal is not None and self._calendar_sync is not None:
                        try:
                            event_repo = EconomicEventRepository(session)
                            conf_score = (
                                res.deterministic_result.strategy.confidence_score
                                if res.deterministic_result
                                else 75
                            )
                            bias = (
                                latest_sent.current_bias.upper()
                                if latest_sent and latest_sent.current_bias
                                else ""
                            )
                            if not bias or "NEUTRAL" in bias:
                                alignment_status = "NEUTRAL_NEWS"
                            elif (
                                res.signal.direction == "BUY" and "BULLISH" in bias
                            ) or (res.signal.direction == "SELL" and "BEARISH" in bias):
                                alignment_status = "ALIGNED"
                            else:
                                alignment_status = "DIVERGENT"

                            if eval_news_status in {"BLACKOUT", "BLOCKED"}:
                                decision_override = "BLOCKED_BY_NEWS"
                            elif eval_news_status == "UNAVAILABLE":
                                decision_override = "NEWS_UNAVAILABLE"
                            else:
                                decision_override = "PASSED"

                            event_repo.record_signal_correlation(
                                signal_id=res.signal.id,
                                technical_score=conf_score or 0,
                                fundamental_score=latest_sent.net_score
                                if latest_sent
                                else 0,
                                news_risk_score=news_risk_info.risk_score
                                if news_risk_info
                                else 0,
                                alignment_status=alignment_status,
                                decision_override=decision_override,
                                sentiment_id=latest_sent.id if latest_sent else None,
                                notes=f"Evaluated with news status {eval_news_status}",
                            )
                        except Exception as corr_err:
                            logger.warning(
                                "Could not record news signal correlation: %s", corr_err
                            )

                    results.append(res)
                except Exception:
                    logger.exception("signal evaluation error for %s", canonical_symbol)

        return results

    def collect_timeframe(self, timeframe: str, *, now: datetime | None = None) -> int:
        """Collect every configured symbol in isolated transactions."""
        interval = timeframe_interval(timeframe)
        current = now or datetime.now(UTC).replace(microsecond=0)
        collection_started = monotonic()
        if current.tzinfo is None or current.utcoffset() != UTC.utcoffset(None):
            raise ValueError("now must be timezone-aware UTC")
        # Use a 2.5x calendar window to guarantee enough trading bars across weekends
        start = current - interval * int(self._lookback_candles * 2.5)
        failures: list[str] = []
        collected = 0
        for canonical_symbol in self._mapper.all_mappings():
            try:
                with session_scope(self._database_url) as session:
                    symbol = SymbolRepository(session).upsert_mapping(
                        canonical_symbol,
                        self._mapper.resolve(canonical_symbol),
                        "metal" if canonical_symbol == "XAUUSD" else "forex",
                    )
                    service = MarketDataCollectionService(
                        CandleCollector(self._gateway, self._mapper),
                        DataValidator(),
                        MarketDataRepository(session),
                        freshness=FreshnessMonitor(
                            timedelta(minutes=20)
                            if timeframe.upper() == "M15"
                            else timedelta(minutes=70)
                        ),
                        alerts=self._alerts,
                        metrics=self._metrics,
                    )
                    result = service.collect(
                        canonical_symbol,
                        timeframe,
                        start,
                        current,
                        symbol.id,
                        now=current,
                    )
                    if self._signal_worker is not None and (
                        not result.candles
                        or result.candles[-1].open_time
                        != expected_open(current, timeframe)
                    ):
                        raise MarketDataError(
                            f"broker {timeframe}: expected closed candle unavailable"
                        )
                    collected += len(result.candles)
            except MarketDataError as exc:
                if self._metrics is not None:
                    self._metrics.mt5_collection_errors.labels(
                        component=f"collect_{timeframe.lower()}"
                    ).inc()
                failures.append(f"{canonical_symbol}: {exc}")
                continue
            except Exception as exc:
                if self._metrics is not None:
                    self._metrics.mt5_collection_errors.labels(
                        component=f"collect_{timeframe.lower()}"
                    ).inc()
                logger.exception(
                    "unexpected error collecting %s/%s", canonical_symbol, timeframe
                )
                failures.append(f"{canonical_symbol}: unexpected error: {exc}")
                continue
        if self._metrics is not None:
            self._metrics.job_duration_seconds.labels(
                job=f"collect_{timeframe.lower()}"
            ).observe(monotonic() - collection_started)
        if failures:
            raise MarketDataError(
                f"{timeframe.upper()} collection failed: {'; '.join(failures)}"
            )
        return collected

    def _refresh_performance(self, current: datetime) -> None:
        """Preserve pre-decision risk inputs; measure the cost of the refresh."""
        started = monotonic()
        try:
            with session_scope(self._database_url) as session:
                expire_due_signals(session, current)
                simulated = evaluate_expired_signals(session, now=current)
                if simulated:
                    logger.info("persisted %d simulated signal outcomes", simulated)
                try:
                    with session.begin_nested():
                        imported = sync_closed_mt5_trades(
                            session, self._gateway, now=current
                        )
                    if imported:
                        logger.info("imported %d matched MT5 closed trades", imported)
                except Exception:
                    logger.exception("MT5 performance synchronization failed")
        except Exception:
            logger.exception("pre-decision performance refresh failed")
        finally:
            duration = monotonic() - started
            logger.info("pre-decision performance refresh duration=%.3fs", duration)
            if self._metrics is not None:
                self._metrics.job_duration_seconds.labels(
                    job="pre_decision_performance_refresh"
                ).observe(duration)

    def _run_secondary_jobs(self, current: datetime) -> None:
        """Run notifications/reports after the primary decision attempt."""
        try:
            with session_scope(self._database_url) as session:
                if self._lifecycle_notifier is not None:
                    try:
                        sent_lifecycle = self._lifecycle_notifier.process_pending(
                            session,
                            quotes=self._lifecycle_quotes(current),
                            now=current,
                        )
                        if sent_lifecycle:
                            logger.info(
                                "dispatched %d trade lifecycle Telegram notifications",
                                sent_lifecycle,
                            )
                    except Exception:
                        logger.exception("trade lifecycle Telegram notification failed")
                if self._notification_scheduler is not None:
                    try:
                        sent_reports = self._notification_scheduler.run_due_reports(
                            session, now=current
                        )
                        if sent_reports:
                            logger.info(
                                "dispatched %d scheduled Telegram reports", sent_reports
                            )
                    except Exception:
                        logger.exception("scheduled Telegram report dispatch failed")
        except Exception:
            logger.exception("secondary market-data jobs failed")

    def run_forever(self, stop_event: Event) -> None:
        """Run scheduled jobs until the supervisor requests shutdown."""
        self._scheduler.run_forever(stop_event)

    def shutdown(self) -> None:
        """Release the MT5 terminal connection when the process exits."""
        gateway = self._gateway
        if isinstance(gateway, ShutdownGateway):
            gateway.shutdown()


def build_process(settings: Settings | None = None) -> MarketDataProcess:
    """Build the production process from validated application settings."""
    current = settings or get_settings()
    metrics = TradingMetrics()

    strategy_engine = StrategyEngine(
        StrategyRegistry(
            {
                TrendPullbackStrategy.name: TrendPullbackStrategy(),
                EMAPullbackStrategy.name: EMAPullbackStrategy(),
                BreakoutRetestStrategy.name: BreakoutRetestStrategy(),
                LiquiditySweepMSSStrategy.name: LiquiditySweepMSSStrategy(),
                MultiStrategyEngine.name: MultiStrategyEngine(
                    enabled_strategies=current.get_enabled_strategies(),
                    min_sl_atr_multiple=current.strategy_min_sl_atr_multiple,
                    min_h1_adx=current.strategy_min_h1_adx,
                ),
            }
        )
    )
    risk_engine = RiskEngine()

    ai_orchestrator: AIOrchestrator | None = None
    if not current.ai_deterministic_only and (
        current.nvidia_api_key is None
        or not current.nvidia_api_key.get_secret_value().strip()
    ):
        raise ValueError(
            "NVIDIA_API_KEY is required for AI validation. "
            "Set BOT_AI_DETERMINISTIC_ONLY=true to explicitly disable AI validation."
        )
    if not current.ai_deterministic_only and current.nvidia_api_key is not None:
        analyst_a = NvidiaProvider(
            current.nvidia_api_key,
            model=current.nvidia_model_a,
            base_url=current.nvidia_base_url,
            timeout_seconds=current.ai_timeout_seconds,
        )
        analyst_b = NvidiaProvider(
            current.nvidia_api_key,
            model=current.nvidia_model_b,
            base_url=current.nvidia_base_url,
            timeout_seconds=current.ai_timeout_seconds,
        )
        fallback_provider: BaseAIProvider | None = None
        if current.ai_fallback_enabled:
            fb_name = current.ai_fallback_provider.strip().lower()
            if fb_name == "openai" and current.openai_api_key is not None:
                fallback_provider = GPTClient(
                    current.openai_api_key,
                    model=current.openai_fallback_model or "gpt-4o-mini",
                    timeout_seconds=current.ai_timeout_seconds,
                )
            elif fb_name == "anthropic" and current.anthropic_api_key is not None:
                fallback_provider = ClaudeClient(
                    current.anthropic_api_key,
                    model="claude-3-5-sonnet-latest",
                )
            elif fb_name == "gemini" and current.gemini_api_key is not None:
                fallback_provider = GeminiClient(
                    current.gemini_api_key,
                    timeout_seconds=current.ai_timeout_seconds,
                )
        fallback_manager = (
            FallbackManager(
                fallback_provider=fallback_provider,
                enabled=current.ai_fallback_enabled,
            )
            if fallback_provider is not None
            else None
        )
        ai_orchestrator = AIOrchestrator(
            (analyst_a, analyst_b),
            timeout_seconds=current.ai_timeout_seconds,
            max_retries=current.ai_max_retries,
            retry_delay_seconds=current.ai_retry_delay_seconds,
            audit_service=AIAuditService(),
            fallback_manager=fallback_manager,
            metrics=metrics,
        )

    notification_service: SignalNotificationService | None = None
    lifecycle_notifier: TradeLifecycleNotifier | None = None
    notification_scheduler: NotificationScheduler | None = None
    chat_ids = current.telegram_chat_ids or current.telegram_allowed_user_ids
    if current.telegram_bot_token is not None and chat_ids:
        sender = HttpTelegramSender(current.telegram_bot_token)
        auth = TelegramAuthorization(set(chat_ids))
        branding = TelegramBrandingService(logo_path=current.telegram_logo_path)
        formatter = TelegramMessageFormatter(
            timezone_name=current.telegram_timezone,
            language=current.telegram_language,
        )
        notification_service = SignalNotificationService(
            sender,
            auth,
            formatter=formatter,
            branding=branding,
        )
        delivery_manager = NotificationDeliveryManager(
            sender,
            auth,
            branding=branding,
            rate_limit_per_second=current.telegram_rate_limit_per_second,
        )
        lifecycle_notifier = TradeLifecycleNotifier(delivery_manager, chat_ids)
        notification_scheduler = NotificationScheduler(delivery_manager, chat_ids)

    signal_worker = SignalGenerationWorker(
        strategy_engine,
        risk_engine,
        ai_orchestrator=ai_orchestrator,
        consensus_persistence=ConsensusPersistenceService(
            ConsensusEngine(
                require_two_analyses=current.ai_require_two_analyses,
                allow_single_model=current.ai_allow_single_model,
            )
        ),
        notification_service=notification_service,
        telegram_chat_ids=chat_ids,
        ai_shadow_mode=current.ai_shadow_mode,
        breakeven_mode=current.tp_breakeven_mode,
        metrics=metrics,
    )

    calendar_sync = CalendarSyncManager()

    return MarketDataProcess(
        MetaTrader5Connector(
            current.mt5_path,
            broker_utc_offset_hours=current.mt5_broker_utc_offset_hours,
            require_known_offset=True,
            deal_clock=configured_deal_clock(current),
        ),
        current.get_mt5_symbol_mappings(),
        current.require_database_url(),
        lookback_candles=current.market_data_lookback_candles,
        poll_seconds=current.market_data_scheduler_poll_seconds,
        news_status=current.news_status,
        alerts=AlertService(LoggingAlertSink()),
        metrics=metrics,
        signal_worker=signal_worker,
        calendar_sync=calendar_sync,
        lifecycle_notifier=lifecycle_notifier,
        notification_scheduler=notification_scheduler,
    )


def main() -> None:
    """Run the supervised market-data worker until interrupted."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_file)
    process = build_process(settings)
    stop_event = Event()

    def request_shutdown(signum: int, _frame: object) -> None:
        del _frame
        logger.info("market-data shutdown requested by signal %s", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, request_shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, request_shutdown)
    try:
        process.run_forever(stop_event)
    finally:
        process.shutdown()


if __name__ == "__main__":
    main()
