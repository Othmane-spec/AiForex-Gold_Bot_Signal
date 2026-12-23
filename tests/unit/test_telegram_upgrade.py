"""Comprehensive tests for the upgraded XAUUSD Telegram notification system."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import (
    NotificationDelivery,
    PerformanceTrade,
    Signal,
    Strategy,
    Symbol,
    TradeExit,
)
from app.telegram.authorization import TelegramAuthorization
from app.telegram.branding import TelegramBrandingService
from app.telegram.delivery import (
    NotificationDeliveryManager,
    NotificationPreferenceRepository,
    NotificationTask,
    TelegramRateLimitError,
)
from app.telegram.lifecycle_notifier import TradeLifecycleNotifier
from app.telegram.pips import (
    calculate_net_pips,
    calculate_pips,
    local_day_utc_bounds,
    resolve_timezone,
    xauusd_pip_size,
)
from app.telegram.reports import (
    DailyReportService,
    NotificationScheduler,
    WeeklyReportService,
)


class RecordingBrandedSender:
    def __init__(self, *, fail_times: int = 0, rate_limit_times: int = 0) -> None:
        self.messages: list[tuple[int, str, tuple[str, ...]]] = []
        self.photos: list[tuple[int, Path, str, tuple[str, ...]]] = []
        self.reply_ids: list[tuple[str, int, int | None]] = []
        self._fail_times = fail_times
        self._rate_limit_times = rate_limit_times
        self._next_msg_id = 1000

    def send_message(
        self,
        chat_id: int,
        text: str,
        buttons: tuple[str, ...] = (),
        *,
        reply_to_message_id: int | None = None,
    ) -> int:
        if self._rate_limit_times > 0:
            self._rate_limit_times -= 1
            raise TelegramRateLimitError(0.01, "429")
        if self._fail_times > 0:
            self._fail_times -= 1
            raise RuntimeError("temporary network failure")
        self._next_msg_id += 1
        self.messages.append((chat_id, text, buttons))
        self.reply_ids.append(("message", chat_id, reply_to_message_id))
        return self._next_msg_id

    def send_photo(
        self,
        chat_id: int,
        photo_path: Path,
        caption: str,
        buttons: tuple[str, ...] = (),
        *,
        reply_to_message_id: int | None = None,
    ) -> int:
        self._next_msg_id += 1
        self.photos.append((chat_id, photo_path, caption, buttons))
        self.reply_ids.append(("photo", chat_id, reply_to_message_id))
        return self._next_msg_id


def _setup_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        sym = Symbol(
            canonical_name="XAUUSD", broker_symbol="XAUUSD", instrument_type="metal"
        )
        strat = Strategy(
            name="multi_strategy", version="1.0.0", configuration={}, active=True
        )
        session.add_all([sym, strat])
        session.commit()
        return engine, sym.id, strat.id


def test_xauusd_pip_and_net_pip_calculations() -> None:
    assert xauusd_pip_size(Decimal("0.01")) == Decimal("0.10")
    assert calculate_pips("BUY", Decimal("2650.50"), Decimal("2660.50")) == Decimal(
        "100.0"
    )
    assert calculate_pips("SELL", Decimal("2650.50"), Decimal("2645.50")) == Decimal(
        "50.0"
    )
    net = calculate_net_pips(
        Decimal("100.0"),
        spread_pips=Decimal("2.5"),
        commission_pips=Decimal("1.5"),
        swap_pips=Decimal("-1.0"),
    )
    assert net == Decimal("95.0")


def test_branding_sends_photo_when_logo_exists_and_splits_long_caption(
    tmp_path: Path,
) -> None:
    logo = tmp_path / "bot_logo.png"
    logo.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    sender = RecordingBrandedSender()
    branding = TelegramBrandingService(logo_path=logo, brand_name="XAUUSD Pro")

    branding.send_branded_message(
        sender, 42, "<b>Short Alert</b>", ("btn:1",), include_logo=True
    )
    assert len(sender.photos) == 1
    assert len(sender.messages) == 0

    long_text = "<b>Header</b>\n" + ("A" * 1100)
    branding.send_branded_message(sender, 42, long_text, ("btn:2",), include_logo=True)
    assert len(sender.photos) == 2
    assert len(sender.messages) == 1
    assert sender.messages[0][1] == long_text


def test_delivery_idempotency_and_retries_with_rate_limit() -> None:
    engine, _, _ = _setup_db()
    sender = RecordingBrandedSender(fail_times=1, rate_limit_times=1)
    manager = NotificationDeliveryManager(
        sender,
        TelegramAuthorization({42}),
        retries=3,
        retry_delay_seconds=0.0,
        sleeper=lambda _: None,
    )
    with Session(engine) as session:
        task = NotificationTask(
            event_key="unique-event-1",
            event_type="TRADE_LIVE",
            chat_id=42,
            html_text="<b>LIVE</b>",
        )
        assert manager.deliver(session, task) == "SENT"
        assert manager.deliver(session, task) == "SKIPPED"
        session.commit()

        rows = session.scalars(select(NotificationDelivery)).all()
        assert len(rows) == 1
        assert rows[0].status == "SENT"
        assert rows[0].attempts == 3
        assert len(sender.messages) == 1


def test_lifecycle_notifier_covers_live_progress_and_completed_without_duplicates() -> (
    None
):
    engine, sym_id, strat_id = _setup_db()
    t0 = datetime(2026, 11, 24, 14, 0, tzinfo=UTC)
    with Session(engine) as session:
        sig = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key="sig-1",
            entry_min=Decimal("2650.00"),
            entry_max=Decimal("2650.50"),
            stop_loss=Decimal("2645.50"),
            take_profit=Decimal("2660.50"),
            take_profit_1=Decimal("2655.50"),
            take_profit_2=Decimal("2660.50"),
            take_profit_3=Decimal("2665.50"),
            risk_reward=Decimal("2.0"),
            confidence=Decimal("0.87"),
            generated_at=t0,
            expires_at=t0 + timedelta(minutes=45),
        )
        session.add(sig)
        session.flush()

        trade = PerformanceTrade(
            signal_id=sig.id,
            source="SIMULATED",
            status="OPEN",
            outcome="OPEN",
            entry_price=Decimal("2650.50"),
            opened_at=t0 + timedelta(minutes=5),
            performance_metadata={},
        )
        session.add(trade)
        session.commit()

        sender = RecordingBrandedSender()
        manager = NotificationDeliveryManager(
            sender, TelegramAuthorization({42}), sleeper=lambda _: None
        )
        # Seed original NEW_SIGNAL delivery with telegram_message_id=1001
        assert (
            manager.deliver(
                session,
                NotificationTask(
                    event_key=f"new-signal:{sig.id}:42",
                    event_type="NEW_SIGNAL",
                    chat_id=42,
                    html_text="<b>ORIGINAL SIGNAL 1</b>",
                    signal_id=sig.id,
                ),
            )
            == "SENT"
        )
        orig_msg_id = manager.get_original_signal_message_id(session, sig.id, 42)
        assert orig_msg_id == 1001

        notifier = TradeLifecycleNotifier(manager, (42,))

        # 1. Trade goes LIVE (sent once, replying to 1001, no inline buttons)
        assert (
            notifier.process_pending(
                session,
                current_bid=Decimal("2651.20"),
                current_ask=Decimal("2651.40"),
                now=t0 + timedelta(minutes=10),
            )
            == 1
        )
        assert "TRADE IS NOW LIVE" in sender.messages[-1][1]
        assert sender.messages[-1][2] == ()
        assert sender.reply_ids[-1] == ("message", 42, 1001)
        assert (
            notifier.process_pending(
                session, current_bid=Decimal("2651.50"), now=t0 + timedelta(minutes=11)
            )
            == 0
        )

        # 2. TP1 reached + Break-even + TP2 reached + Closed WIN
        session.add_all(
            [
                TradeExit(
                    performance_trade_id=trade.id,
                    target="TP1",
                    price=Decimal("2655.50"),
                    allocation=Decimal("0.40"),
                    realized_r=Decimal("0.40"),
                    occurred_at=t0 + timedelta(minutes=20),
                    source="SIMULATED",
                ),
                TradeExit(
                    performance_trade_id=trade.id,
                    target="TP2",
                    price=Decimal("2660.50"),
                    allocation=Decimal("0.60"),
                    realized_r=Decimal("1.20"),
                    occurred_at=t0 + timedelta(minutes=45),
                    source="SIMULATED",
                ),
            ]
        )
        trade.status = "CLOSED"
        trade.outcome = "WIN"
        trade.realized_r = Decimal("1.60")
        trade.realized_pnl = Decimal("800.00")
        trade.closed_at = t0 + timedelta(minutes=45)
        session.commit()

        sent_after_close = notifier.process_pending(
            session, now=t0 + timedelta(minutes=46)
        )
        assert sent_after_close == 3  # TP1, TP2, TRADE_COMPLETED
        assert any("TAKE PROFIT 1 REACHED" in m[1] for m in sender.messages)
        assert any("TRADE COMPLETED" in m[1] for m in sender.messages)
        # All 4 lifecycle replies (LIVE, TP1, TP2, COMPLETED) point to msg 1001
        assert all(reply_id == 1001 for _, _, reply_id in sender.reply_ids[1:])
        assert all(btns == () for _, _, btns in sender.messages[1:])


def test_daily_weekly_reports_exclude_rejected_open_and_respect_casablanca_tz() -> None:
    engine, sym_id, strat_id = _setup_db()
    # 2026-11-27 is a Friday; 22:30 Africa/Casablanca local time
    casablanca_tz = resolve_timezone("Africa/Casablanca")
    friday_utc = datetime(2026, 11, 27, 22, 30, tzinfo=casablanca_tz).astimezone(UTC)
    with Session(engine) as session:
        # 1. Validated winning trade with partial exits (must not double count)
        s_win = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key="s-win",
            entry_min=Decimal("2650.00"),
            entry_max=Decimal("2650.00"),
            stop_loss=Decimal("2645.00"),
            take_profit=Decimal("2660.00"),
            risk_reward=Decimal("2.0"),
            generated_at=friday_utc - timedelta(hours=2),
            expires_at=friday_utc,
        )
        # 2. Rejected signal (must NOT be counted as executed trade)
        s_rej = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="SELL",
            status="REJECTED",
            idempotency_key="s-rej",
            entry_min=Decimal("2650.00"),
            entry_max=Decimal("2650.00"),
            stop_loss=Decimal("2655.00"),
            take_profit=Decimal("2640.00"),
            risk_reward=Decimal("2.0"),
            generated_at=friday_utc - timedelta(hours=2),
            expires_at=friday_utc,
        )
        # 3. Open trade (must NOT be counted as completed trade)
        s_open = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key="s-open",
            entry_min=Decimal("2650.00"),
            entry_max=Decimal("2650.00"),
            stop_loss=Decimal("2645.00"),
            take_profit=Decimal("2660.00"),
            risk_reward=Decimal("2.0"),
            generated_at=friday_utc - timedelta(hours=1),
            expires_at=friday_utc,
        )
        session.add_all([s_win, s_rej, s_open])
        session.flush()

        t_win = PerformanceTrade(
            signal_id=s_win.id,
            source="SIMULATED",
            status="CLOSED",
            outcome="WIN",
            entry_price=Decimal("2650.00"),
            realized_pnl=Decimal("500.00"),
            realized_r=Decimal("1.50"),
            opened_at=friday_utc - timedelta(hours=2),
            closed_at=friday_utc - timedelta(minutes=30),
            performance_metadata={},
        )
        t_rej_bad = PerformanceTrade(
            signal_id=s_rej.id,
            source="SIMULATED",
            status="CLOSED",
            outcome="LOSS",
            entry_price=Decimal("2650.00"),
            realized_pnl=Decimal("-500.00"),
            realized_r=Decimal("-1.0"),
            opened_at=friday_utc - timedelta(hours=2),
            closed_at=friday_utc - timedelta(minutes=20),
            performance_metadata={},
        )
        t_open = PerformanceTrade(
            signal_id=s_open.id,
            source="SIMULATED",
            status="OPEN",
            outcome="OPEN",
            entry_price=Decimal("2650.00"),
            opened_at=friday_utc - timedelta(minutes=10),
            performance_metadata={},
        )
        session.add_all([t_win, t_rej_bad, t_open])
        session.flush()
        session.add_all(
            [
                TradeExit(
                    performance_trade_id=t_win.id,
                    target="TP1",
                    price=Decimal("2655.00"),
                    allocation=Decimal("0.50"),
                    realized_r=Decimal("0.50"),
                    occurred_at=friday_utc - timedelta(minutes=45),
                    source="SIMULATED",
                ),
                TradeExit(
                    performance_trade_id=t_win.id,
                    target="TP2",
                    price=Decimal("2660.00"),
                    allocation=Decimal("0.50"),
                    realized_r=Decimal("1.00"),
                    occurred_at=friday_utc - timedelta(minutes=30),
                    source="SIMULATED",
                ),
            ]
        )
        session.commit()

        daily = DailyReportService().build_report(
            session, report_date=friday_utc.date(), timezone_name="Africa/Casablanca"
        )
        assert daily.total_trades == 1
        assert daily.winning_trades == 1
        assert daily.losing_trades == 0
        # Weighted: 50 pips * 0.5 + 100 pips * 0.5 = 75.0 pips
        assert daily.net_pips == Decimal("75.0")
        assert daily.signals_generated == 3
        assert daily.signals_approved == 2
        assert daily.signals_rejected == 1

        weekly = WeeklyReportService().build_report(
            session, anchor_date=friday_utc.date(), timezone_name="Africa/Casablanca"
        )
        assert weekly.total_trades == 1
        assert weekly.net_pips == Decimal("75.0")

        # Scheduler runs daily (22:00) and weekly (Fri 22:05) at 22:30 Casablanca
        sender = RecordingBrandedSender()
        manager = NotificationDeliveryManager(
            sender, TelegramAuthorization({42}), sleeper=lambda _: None
        )
        scheduler = NotificationScheduler(manager, (42,))
        pref = NotificationPreferenceRepository().get_or_create(session)
        pref.timezone = "Africa/Casablanca"
        pref.daily_report_time = "22:00"
        pref.weekly_report_day = "FRIDAY"
        pref.weekly_report_time = "22:05"
        session.commit()

        # 22:30 Africa/Casablanca -> daily (22:00) and weekly (Fri 22:05) are due
        assert scheduler.run_due_reports(session, now=friday_utc) == 2
        assert (
            scheduler.run_due_reports(session, now=friday_utc + timedelta(minutes=5))
            == 0
        )
        assert any("DAILY TRADING REPORT" in m[1] for m in sender.messages)
        assert any("WEEKLY TRADING REPORT" in m[1] for m in sender.messages)


def test_casablanca_timezone_bounds() -> None:
    target_day = datetime(2026, 11, 24).date()
    start_utc, end_utc = local_day_utc_bounds(target_day, "Africa/Casablanca")
    assert end_utc - start_utc == timedelta(hours=24)
    expected_start = datetime(
        2026, 11, 24, 0, 0, tzinfo=resolve_timezone("Africa/Casablanca")
    ).astimezone(UTC)
    assert start_utc == expected_start


def test_simultaneous_signals_reply_to_exact_original_message_per_chat() -> None:
    from app.telegram.notifications import HttpTelegramSender

    assert HttpTelegramSender._build_reply_parameters(42, 777) == {
        "message_id": 777,
        "chat_id": 42,
        "allow_sending_without_reply": False,
    }

    engine, sym_id, strat_id = _setup_db()
    t0 = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)
    with Session(engine) as session:
        sig1 = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key="sim-1",
            entry_min=Decimal("2650.00"),
            entry_max=Decimal("2650.50"),
            stop_loss=Decimal("2645.50"),
            take_profit=Decimal("2660.50"),
            risk_reward=Decimal("2.0"),
            generated_at=t0,
            expires_at=t0 + timedelta(minutes=45),
        )
        sig2 = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="SELL",
            status="SENT",
            idempotency_key="sim-2",
            entry_min=Decimal("2670.00"),
            entry_max=Decimal("2670.50"),
            stop_loss=Decimal("2675.50"),
            take_profit=Decimal("2660.50"),
            risk_reward=Decimal("2.0"),
            generated_at=t0 + timedelta(minutes=1),
            expires_at=t0 + timedelta(minutes=46),
        )
        sig_unlinked = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key="sim-unlinked",
            entry_min=Decimal("2640.00"),
            entry_max=Decimal("2640.50"),
            stop_loss=Decimal("2635.50"),
            take_profit=Decimal("2650.50"),
            risk_reward=Decimal("2.0"),
            generated_at=t0 + timedelta(minutes=2),
            expires_at=t0 + timedelta(minutes=47),
        )
        session.add_all([sig1, sig2, sig_unlinked])
        session.flush()

        t1 = PerformanceTrade(
            signal_id=sig1.id,
            source="SIMULATED",
            status="OPEN",
            outcome="OPEN",
            entry_price=Decimal("2650.50"),
            opened_at=t0 + timedelta(minutes=5),
            performance_metadata={},
        )
        t2 = PerformanceTrade(
            signal_id=sig2.id,
            source="SIMULATED",
            status="CLOSED",
            outcome="WIN",
            entry_price=Decimal("2670.00"),
            realized_pnl=Decimal("600.00"),
            realized_r=Decimal("1.2"),
            opened_at=t0 + timedelta(minutes=6),
            closed_at=t0 + timedelta(minutes=20),
            performance_metadata={},
        )
        t_unlinked = PerformanceTrade(
            signal_id=sig_unlinked.id,
            source="SIMULATED",
            status="OPEN",
            outcome="OPEN",
            entry_price=Decimal("2640.50"),
            opened_at=t0 + timedelta(minutes=7),
            performance_metadata={},
        )
        session.add_all([t1, t2, t_unlinked])
        session.commit()

        sender = RecordingBrandedSender()
        manager = NotificationDeliveryManager(
            sender, TelegramAuthorization({42, 99}), sleeper=lambda _: None
        )
        for sig in (sig1, sig2):
            for cid in (42, 99):
                manager.deliver(
                    session,
                    NotificationTask(
                        event_key=f"new-signal:{sig.id}:{cid}",
                        event_type="NEW_SIGNAL",
                        chat_id=cid,
                        html_text=f"Signal {sig.id}",
                        signal_id=sig.id,
                    ),
                )

        notifier = TradeLifecycleNotifier(manager, (42, 99))
        sent = notifier.process_pending(
            session,
            current_bid=Decimal("2652.00"),
            current_ask=Decimal("2652.20"),
            now=t0 + timedelta(minutes=25),
        )
        assert sent == 4

        deliveries = session.scalars(select(NotificationDelivery)).all()
        by_key = {d.event_key: d for d in deliveries}
        assert by_key[f"trade-live:{sig1.id}:42"].reply_to_message_id == 1001
        assert by_key[f"trade-live:{sig1.id}:99"].reply_to_message_id == 1002
        assert by_key[f"trade-completed:{sig2.id}:42"].reply_to_message_id == 1003
        assert by_key[f"trade-completed:{sig2.id}:99"].reply_to_message_id == 1004
        assert f"trade-live:{sig_unlinked.id}:42" not in by_key


@pytest.mark.parametrize("symbol", ["XAUUSD", "EURUSD"])
def test_live_signal_activation_without_performance_trade_row(symbol: str) -> None:
    engine, sym_id, strat_id = _setup_db()
    with Session(engine) as session:
        if symbol == "EURUSD":
            instrument = Symbol(
                canonical_name=symbol, broker_symbol="EURUSDm", instrument_type="forex"
            )
            session.add(instrument)
            session.flush()
            sym_id = instrument.id
        t0 = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5)
        sig = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            idempotency_key="live-no-trade-1",
            direction="SELL",
            timeframe="M15",
            entry_min=Decimal("3461.69"),
            entry_max=Decimal("3461.84"),
            stop_loss=Decimal("3513.53"),
            take_profit=Decimal("3358.00"),
            take_profit_1=Decimal("3409.85"),
            take_profit_2=Decimal("3358.00"),
            risk_reward=Decimal("2.0"),
            status="SENT",
            generated_at=t0,
            expires_at=t0 + timedelta(minutes=45),
        )
        session.add(sig)
        session.commit()

        sender = RecordingBrandedSender()
        manager = NotificationDeliveryManager(
            sender, TelegramAuthorization({42}), sleeper=lambda _: None
        )
        manager.deliver(
            session,
            NotificationTask(
                event_key=f"new-signal:{sig.id}:42",
                event_type="NEW_SIGNAL",
                chat_id=42,
                html_text="Signal SELL",
                signal_id=sig.id,
            ),
        )

        notifier = TradeLifecycleNotifier(manager, (42,))
        # Price outside entry zone (still above entry_max) -> no TRADE_LIVE yet
        assert (
            notifier.process_pending(
                session,
                quotes={
                    "XAUUSD": (
                        Decimal("3461.75") if symbol == "EURUSD" else Decimal("3470"),
                        Decimal("3470.30"),
                        Decimal("0"),
                    )
                },
                now=t0 + timedelta(minutes=1),
            )
            == 0
        )

        # Price enters zone -> TRADE_LIVE dispatched as native reply
        sent = notifier.process_pending(
            session,
            quotes={symbol: (Decimal("3461.75"), Decimal("3462.05"), Decimal("0"))},
            now=t0 + timedelta(minutes=2),
        )
        assert sent == 1
        assert len(sender.messages) == 2
        assert "NO EXECUTION CONFIRMED" in sender.messages[1][1]
        assert symbol in sender.messages[1][1]
        delivery = session.scalar(
            select(NotificationDelivery).where(
                NotificationDelivery.event_key == f"price-observation:{sig.id}:42"
            )
        )
        assert delivery is not None
        assert delivery.reply_to_message_id == 1001

        # Subsequent call is deduplicated
        assert (
            notifier.process_pending(
                session,
                current_bid=Decimal("3460.00"),
                current_ask=Decimal("3460.30"),
                now=t0 + timedelta(minutes=3),
            )
            == 0
        )
