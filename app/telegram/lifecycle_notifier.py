"""Automated trade lifecycle notifier for live, progress, and completed events."""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Iterable
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.database.models.entities import (
    MarketCandle,
    NotificationDelivery,
    PerformanceTrade,
    Signal,
    TradeExit,
)
from app.telegram.delivery import (
    NotificationDeliveryManager,
    NotificationPreferenceRepository,
    NotificationTask,
)
from app.telegram.formatter import TelegramMessageFormatter
from app.telegram.pips import calculate_pips, format_duration
from app.telegram.types import (
    TradeCompletedEvent,
    TradeLiveEvent,
    TradeProgressEvent,
)

logger = logging.getLogger(__name__)


class TradeLifecycleNotifier:
    """Detect trade state transitions and dispatch deduplicated Telegram alerts."""

    def __init__(
        self,
        delivery_manager: NotificationDeliveryManager,
        chat_ids: Iterable[int],
        *,
        pref_repo: NotificationPreferenceRepository | None = None,
    ) -> None:
        self._delivery = delivery_manager
        self._chat_ids = tuple(chat_ids)
        self._pref_repo = pref_repo or NotificationPreferenceRepository()
        # No longer needed – filter is now in SQL, kept for compat
        self._missing_reply_logged: set[tuple[UUID, int]] = set()

    def process_pending(
        self,
        session: Session,
        *,
        current_bid: Decimal | None = None,
        current_ask: Decimal | None = None,
        now: datetime | None = None,
    ) -> int:
        """Inspect active and recently closed trades and send any unseen lifecycle alerts."""
        if not self._chat_ids:
            return 0
        current = now or datetime.now(UTC)
        pref = self._pref_repo.get_or_create(session)
        formatter = TelegramMessageFormatter(
            timezone_name=pref.timezone, language=pref.language
        )

        # Only process signals that have an actual NEW_SIGNAL delivery record
        # (i.e. were published via the new Telegram system and have a telegram_message_id).
        # This permanently eliminates WARNING spam for pre-existing / simulated signals
        # that were never sent through the notification pipeline.
        new_signal_subq = (
            select(NotificationDelivery.id)
            .where(
                NotificationDelivery.signal_id == Signal.id,
                NotificationDelivery.event_type == "NEW_SIGNAL",
            )
            .correlate(Signal)
            .exists()
        )

        lookback_cutoff = current - timedelta(hours=48)
        rows = session.execute(
            select(PerformanceTrade, Signal)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(
                Signal.status != "REJECTED",
                Signal.generated_at >= lookback_cutoff,
                PerformanceTrade.status.in_(("OPEN", "CLOSED")),
                new_signal_subq,  # ← ONLY signals published via our notification system
            )
            .order_by(Signal.generated_at.desc())
            .limit(50)
        ).all()

        sent_count = 0
        for trade, signal in rows:
            entry_price = trade.entry_price or (
                signal.entry_max if signal.direction == "BUY" else signal.entry_min
            )

            # Resolve original Telegram message_id per chat_id.
            # The SQL query already guarantees a NEW_SIGNAL delivery exists for this signal,
            # so a missing telegram_message_id here means it was sent but the message_id
            # was not captured (e.g. API parse failure) — log once at WARNING, then skip.
            chat_reply_ids: dict[int, int] = {}
            for chat_id in self._chat_ids:
                orig_msg_id = self._delivery.get_original_signal_message_id(
                    session, signal.id, chat_id
                )
                if orig_msg_id is None:
                    key = (signal.id, chat_id)
                    if key not in self._missing_reply_logged:
                        self._missing_reply_logged.add(key)
                        logger.warning(
                            "Signal %s was published to chat %s but telegram_message_id "
                            "was not captured — lifecycle reply will be skipped.",
                            signal.id,
                            chat_id,
                        )
                else:
                    chat_reply_ids[chat_id] = orig_msg_id

            if not chat_reply_ids:
                continue

            # 1. TRADE IS NOW LIVE (only once per activation)
            if trade.opened_at is not None and trade.status == "OPEN":
                live_price = (
                    (current_bid if signal.direction == "BUY" else current_ask)
                    or entry_price
                )
                floating_pips = calculate_pips(signal.direction, entry_price, live_price)
                live_event = TradeLiveEvent(
                    signal_id=signal.id,
                    symbol="XAUUSD",
                    direction=signal.direction,
                    entry_price=entry_price,
                    current_price=live_price,
                    floating_pips=floating_pips,
                    activated_at=trade.opened_at,
                    duration_text=format_duration(trade.opened_at, current),
                )
                html_text = formatter.format_trade_live(live_event)
                for chat_id, orig_msg_id in chat_reply_ids.items():
                    res = self._delivery.deliver(
                        session,
                        NotificationTask(
                            event_key=f"trade-live:{signal.id}:{chat_id}",
                            event_type="TRADE_LIVE",
                            chat_id=chat_id,
                            html_text=html_text,
                            buttons=(),
                            signal_id=signal.id,
                            include_logo=False,
                            reply_to_message_id=orig_msg_id,
                        ),
                        pref=pref,
                        now=current,
                    )
                    if res == "SENT":
                        sent_count += 1

            # 2. TRADE PROGRESS (TP1 / TP2 / TP3 / BE / SL / PARTIAL)
            exits = session.scalars(
                select(TradeExit)
                .where(TradeExit.performance_trade_id == trade.id)
                .order_by(TradeExit.occurred_at.asc())
            ).all()
            seen_targets = {e.target.upper() for e in exits}
            all_targets = ["TP1", "TP2"] + (["TP3"] if signal.take_profit_3 else [])

            for exit_row in exits:
                target_upper = exit_row.target.upper()
                if target_upper == "SL" and trade.status == "CLOSED":
                    # Handled cleanly by TRADE_COMPLETED to avoid double noise on pure SL close
                    continue
                label_map = {
                    "TP1": "TP1_REACHED",
                    "TP2": "TP2_REACHED",
                    "TP3": "TP3_REACHED",
                    "BE": "BREAK_EVEN",
                    "SL": "SL_REACHED",
                    "PARTIAL": "PARTIAL_CLOSE",
                }
                event_label = label_map.get(target_upper, "PARTIAL_CLOSE")
                remaining = tuple(t for t in all_targets if t not in seen_targets)
                realized_pips = calculate_pips(
                    signal.direction, entry_price, exit_row.price
                )
                pos_status = (
                    "CLOSED" if trade.status == "CLOSED" else "POSITION ACTIVE (BE PROTECTED)" if "TP1" in seen_targets else "POSITION ACTIVE"
                )
                progress_event = TradeProgressEvent(
                    signal_id=signal.id,
                    symbol="XAUUSD",
                    direction=signal.direction,
                    event_label=event_label,
                    trigger_price=exit_row.price,
                    realized_pips=realized_pips,
                    remaining_targets=remaining,
                    position_status=pos_status,
                    occurred_at=exit_row.occurred_at,
                )
                html_text = formatter.format_trade_progress(progress_event)
                for chat_id, orig_msg_id in chat_reply_ids.items():
                    res = self._delivery.deliver(
                        session,
                        NotificationTask(
                            event_key=f"trade-progress:{signal.id}:{target_upper}:{chat_id}",
                            event_type="TRADE_PROGRESS",
                            chat_id=chat_id,
                            html_text=html_text,
                            buttons=(),
                            signal_id=signal.id,
                            include_logo=False,
                            reply_to_message_id=orig_msg_id,
                        ),
                        pref=pref,
                        now=current,
                    )
                    if res == "SENT":
                        sent_count += 1

            # 3. TRADE COMPLETED
            if trade.status == "CLOSED" and trade.closed_at is not None:
                last_exit = exits[-1] if exits else None
                exit_price = last_exit.price if last_exit else entry_price
                gross_pips = self._compute_weighted_pips(
                    signal.direction, entry_price, exits, fallback_exit=exit_price
                )
                # Net pips matches gross pips for simulated trades or reflects actual exit
                net_pips = gross_pips
                result_label = self._resolve_result_label(trade.outcome, exits)
                completed_event = TradeCompletedEvent(
                    signal_id=signal.id,
                    symbol="XAUUSD",
                    direction=signal.direction,
                    entry_price=entry_price,
                    exit_price=exit_price,
                    result_label=result_label,
                    net_pips=net_pips,
                    gross_pips=gross_pips,
                    financial_pnl=trade.realized_pnl or Decimal("0"),
                    duration_text=format_duration(trade.opened_at, trade.closed_at),
                    outcome=trade.outcome,
                    closed_at=trade.closed_at,
                )
                html_text = formatter.format_trade_completed(completed_event)
                for chat_id, orig_msg_id in chat_reply_ids.items():
                    res = self._delivery.deliver(
                        session,
                        NotificationTask(
                            event_key=f"trade-completed:{signal.id}:{chat_id}",
                            event_type="TRADE_COMPLETED",
                            chat_id=chat_id,
                            html_text=html_text,
                            buttons=(),
                            signal_id=signal.id,
                            include_logo=True,
                            reply_to_message_id=orig_msg_id,
                        ),
                        pref=pref,
                        now=current,
                    )
                    if res == "SENT":
                        sent_count += 1

        # 4. LIVE SIGNAL ACTIVATION (before PerformanceTrade row exists)
        has_trade_subq = (
            select(PerformanceTrade.id)
            .where(PerformanceTrade.signal_id == Signal.id)
            .correlate(Signal)
            .exists()
        )
        active_signals = session.scalars(
            select(Signal)
            .where(
                Signal.status.in_(("SENT", "ACCEPTED", "EXECUTED")),
                Signal.generated_at >= lookback_cutoff,
                Signal.expires_at > current,
                new_signal_subq,
                ~has_trade_subq,
            )
            .order_by(Signal.generated_at.desc())
            .limit(20)
        ).all()

        for signal in active_signals:
            chat_reply_ids = {}
            for chat_id in self._chat_ids:
                orig_msg_id = self._delivery.get_original_signal_message_id(
                    session, signal.id, chat_id
                )
                if orig_msg_id is not None:
                    chat_reply_ids[chat_id] = orig_msg_id
            if not chat_reply_ids:
                continue

            entry_price = (
                signal.entry_max if signal.direction == "BUY" else signal.entry_min
            )
            live_price = current_ask if signal.direction == "BUY" else current_bid
            activated_at: datetime | None = None

            if live_price is not None:
                if signal.entry_min <= live_price <= signal.entry_max:
                    activated_at = current
                elif (
                    (current - signal.generated_at.astimezone(UTC) if signal.generated_at.tzinfo else current - signal.generated_at.replace(tzinfo=UTC))
                    <= timedelta(minutes=20)
                ):
                    if (
                        signal.direction == "SELL"
                        and signal.entry_min - Decimal("5.0") <= live_price <= signal.entry_max
                    ) or (
                        signal.direction == "BUY"
                        and signal.entry_min <= live_price <= signal.entry_max + Decimal("5.0")
                    ):
                        activated_at = current

            if activated_at is None:
                gen_utc = (
                    signal.generated_at.astimezone(UTC)
                    if signal.generated_at.tzinfo
                    else signal.generated_at.replace(tzinfo=UTC)
                )
                candle_window_start = gen_utc - timedelta(minutes=15)
                candles = session.scalars(
                    select(MarketCandle)
                    .where(
                        MarketCandle.symbol_id == signal.symbol_id,
                        MarketCandle.timeframe == signal.timeframe,
                        MarketCandle.open_time >= candle_window_start,
                        MarketCandle.open_time <= signal.expires_at,
                    )
                    .order_by(MarketCandle.open_time.asc())
                ).all()
                for c in candles:
                    if c.low <= entry_price <= c.high:
                        activated_at = max(gen_utc, c.open_time.astimezone(UTC) if c.open_time.tzinfo else c.open_time.replace(tzinfo=UTC))
                        break

            if activated_at is None:
                continue

            effective_price = live_price if live_price is not None else entry_price
            floating_pips = calculate_pips(
                signal.direction, entry_price, effective_price
            )
            live_event = TradeLiveEvent(
                signal_id=signal.id,
                symbol="XAUUSD",
                direction=signal.direction,
                entry_price=entry_price,
                current_price=effective_price,
                floating_pips=floating_pips,
                activated_at=activated_at,
                duration_text=format_duration(activated_at, current),
            )
            html_text = formatter.format_trade_live(live_event)
            for chat_id, orig_msg_id in chat_reply_ids.items():
                res = self._delivery.deliver(
                    session,
                    NotificationTask(
                        event_key=f"trade-live:{signal.id}:{chat_id}",
                        event_type="TRADE_LIVE",
                        chat_id=chat_id,
                        html_text=html_text,
                        buttons=(),
                        signal_id=signal.id,
                        include_logo=False,
                        reply_to_message_id=orig_msg_id,
                    ),
                    pref=pref,
                    now=current,
                )
                if res == "SENT":
                    sent_count += 1

        return sent_count

    @staticmethod
    def _compute_weighted_pips(
        direction: str,
        entry_price: Decimal,
        exits: list[TradeExit],
        *,
        fallback_exit: Decimal,
    ) -> Decimal:
        if not exits:
            return calculate_pips(direction, entry_price, fallback_exit)
        total = Decimal("0")
        for ex in exits:
            total += calculate_pips(direction, entry_price, ex.price) * ex.allocation
        return total.quantize(Decimal("0.1"))

    @staticmethod
    def _resolve_result_label(outcome: str, exits: list[TradeExit]) -> str:
        targets = [e.target.upper() for e in exits]
        if "TP3" in targets:
            return "TAKE PROFIT 3"
        if "TP2" in targets:
            return "TAKE PROFIT 2"
        if "TP1" in targets and "BE" in targets:
            return "TP1 + BREAK-EVEN"
        if "TP1" in targets:
            return "TAKE PROFIT 1"
        if "BE" in targets or outcome == "BREAK_EVEN":
            return "BREAK-EVEN"
        if "SL" in targets or outcome == "LOSS":
            return "STOP LOSS"
        return outcome.replace("_", " ")
