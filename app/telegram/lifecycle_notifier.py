"""Automated trade lifecycle notifier for live, progress, and completed events."""

import logging
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from html import escape
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database.models.entities import (
    NotificationDelivery,
    PerformanceTrade,
    Signal,
    Symbol,
    TradeExit,
)
from app.monitoring.metrics import TradingMetrics
from app.performance.broker_history import VERSION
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
        metrics: TradingMetrics | None = None,
    ) -> None:
        self._delivery = delivery_manager
        self._chat_ids = tuple(chat_ids)
        self._pref_repo = pref_repo or NotificationPreferenceRepository()
        self._metrics = metrics or TradingMetrics()
        # No longer needed – filter is now in SQL, kept for compat
        self._missing_reply_logged: set[tuple[UUID, int]] = set()

    def process_pending(
        self,
        session: Session,
        *,
        current_bid: Decimal | None = None,
        current_ask: Decimal | None = None,
        quotes: Mapping[str, tuple[Decimal, Decimal, Decimal]] | None = None,
        now: datetime | None = None,
    ) -> int:
        """Inspect active/closed trades and send any unseen lifecycle alerts."""
        if not self._chat_ids:
            return 0
        current = now or datetime.now(UTC)
        pref = self._pref_repo.get_or_create(session)
        formatter = TelegramMessageFormatter(
            timezone_name=pref.timezone, language=pref.language
        )

        # Only process signals with an actual NEW_SIGNAL delivery record (i.e.
        # published via the new Telegram system with a telegram_message_id), eliminating
        # WARNING spam for pre-existing / simulated signals never sent via pipeline.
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
            select(PerformanceTrade, Signal, Symbol.canonical_name)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .join(Symbol, Symbol.id == Signal.symbol_id)
            .where(
                Signal.status != "REJECTED",
                or_(
                    PerformanceTrade.source == "ACTUAL",
                    Signal.generated_at >= lookback_cutoff,
                ),
                PerformanceTrade.status.in_(("OPEN", "CLOSED")),
                new_signal_subq,  # ← ONLY signals published via our notification system
            )
            .order_by(Signal.generated_at.desc())
        ).all()

        sent_count = 0
        for trade, signal, symbol in rows:
            meta = trade.performance_metadata or {}
            if trade.source == "ACTUAL" and (
                meta.get("reconciliation_version") != VERSION
                or meta.get("match_status") != "MATCHED"
            ):
                continue
            bid, ask, _ = self._quote(symbol, quotes, current_bid, current_ask)
            entry_price = trade.entry_price or (
                signal.entry_max if signal.direction == "BUY" else signal.entry_min
            )

            # Resolve original Telegram message_id per chat_id. The SQL query already
            # guarantees a NEW_SIGNAL delivery exists, so a missing message_id means
            # it was not captured (e.g. parse failure) — log once at WARNING, then skip.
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
                            "Signal %s published to chat %s but telegram_message_id "
                            "was not captured — lifecycle reply will be skipped.",
                            signal.id,
                            chat_id,
                        )
                else:
                    chat_reply_ids[chat_id] = orig_msg_id

            if not chat_reply_ids:
                continue

            if trade.source == "ACTUAL":
                # Use the verified deal ledger and separate deduplication keys.
                # No TP or BE label is inferred from a price match.
                messages = []
                if trade.status == "OPEN":
                    messages.append(
                        (
                            "open",
                            "BROKER_POSITION_OPEN",
                            f"Verified open {escape(symbol)} "
                            f"{escape(signal.direction)} position.",
                        )
                    )
                for deal in meta.get("deals", []):
                    if deal["entry"] in {"OUT", "OUT_BY"}:
                        ticket = str(deal["ticket"])
                        messages.append(
                            (
                                f"deal:{ticket}",
                                "BROKER_EXIT",
                                f"Exit deal {escape(ticket)}, "
                                f"volume {escape(str(deal['volume']))}, "
                                f"price {escape(str(deal['price']))}, net deal amount "
                                f"{escape(str(deal['net']))} "
                                f"{escape(str(meta['currency']))}.",
                            )
                        )
                if trade.status == "CLOSED":
                    messages.append(
                        (
                            "closed",
                            "BROKER_POSITION_CLOSED",
                            "Position fully closed. Net broker PnL "
                            f"{escape(str(trade.realized_pnl))} "
                            f"{escape(str(meta['currency']))}. R on declared risk "
                            f"{escape(str(trade.realized_r))}.",
                        )
                    )
                for broker_event_key, event_type, content in messages:
                    for chat_id, orig_msg_id in chat_reply_ids.items():
                        res = self._delivery.deliver(
                            session,
                            NotificationTask(
                                event_key=f"broker:{trade.id}:{broker_event_key}:{chat_id}",
                                event_type=event_type,
                                chat_id=chat_id,
                                html_text="<b>ACTUAL — BROKER VERIFIED</b>\n" + content,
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
                continue

            prefix = "<b>SIMULATED — ESTIMATED, NOT BROKER EXECUTION</b>\n"

            # 1. TRADE IS NOW LIVE (only once per activation)
            if trade.opened_at is not None and trade.status == "OPEN":
                live_price = (bid if signal.direction == "BUY" else ask) or entry_price
                floating_pips = calculate_pips(
                    signal.direction, entry_price, live_price, symbol=symbol
                )
                live_event = TradeLiveEvent(
                    signal_id=signal.id,
                    symbol=symbol,
                    direction=signal.direction,
                    entry_price=entry_price,
                    current_price=live_price,
                    floating_pips=floating_pips,
                    activated_at=trade.opened_at,
                    duration_text=format_duration(trade.opened_at, current),
                )
                html_text = prefix + formatter.format_trade_live(live_event)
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
                        self._metrics.lifecycle_events.labels(
                            event_type="TRADE_LIVE"
                        ).inc()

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
                    # Handled by TRADE_COMPLETED to avoid double noise on pure SL close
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
                    signal.direction, entry_price, exit_row.price, symbol=symbol
                )
                pos_status = "CLOSED" if trade.status == "CLOSED" else "POSITION ACTIVE"
                progress_event = TradeProgressEvent(
                    signal_id=signal.id,
                    symbol=symbol,
                    direction=signal.direction,
                    event_label=event_label,
                    trigger_price=exit_row.price,
                    realized_pips=realized_pips,
                    remaining_targets=remaining,
                    position_status=pos_status,
                    occurred_at=exit_row.occurred_at,
                )
                html_text = prefix + formatter.format_trade_progress(progress_event)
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
                        self._metrics.lifecycle_events.labels(
                            event_type="TRADE_PROGRESS"
                        ).inc()

            # 3. TRADE COMPLETED
            if trade.status == "CLOSED" and trade.closed_at is not None:
                last_exit = exits[-1] if exits else None
                exit_price = last_exit.price if last_exit else entry_price
                gross_pips = self._compute_weighted_pips(
                    signal.direction,
                    entry_price,
                    exits,
                    fallback_exit=exit_price,
                    symbol=symbol,
                )
                # Net pips matches gross pips for simulated trades
                net_pips = gross_pips
                result_label = self._resolve_result_label(trade.outcome, exits)
                completed_event = TradeCompletedEvent(
                    signal_id=signal.id,
                    symbol=symbol,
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
                html_text = prefix + formatter.format_trade_completed(completed_event)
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
                        self._metrics.lifecycle_events.labels(
                            event_type="TRADE_COMPLETED"
                        ).inc()

        # 4. LIVE SIGNAL ACTIVATION (before PerformanceTrade row exists)
        has_trade_subq = (
            select(PerformanceTrade.id)
            .where(PerformanceTrade.signal_id == Signal.id)
            .correlate(Signal)
            .exists()
        )
        active_signals = session.execute(
            select(Signal, Symbol.canonical_name)
            .join(Symbol, Symbol.id == Signal.symbol_id)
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

        for signal, symbol in active_signals:
            bid, ask, tolerance = self._quote(symbol, quotes, current_bid, current_ask)
            chat_reply_ids = {}
            for chat_id in self._chat_ids:
                orig_msg_id = self._delivery.get_original_signal_message_id(
                    session, signal.id, chat_id
                )
                if orig_msg_id is not None:
                    chat_reply_ids[chat_id] = orig_msg_id
            if not chat_reply_ids:
                continue

            entry_price_val = (
                signal.entry_max if signal.direction == "BUY" else signal.entry_min
            )
            live_quote: Decimal | None = ask if signal.direction == "BUY" else bid
            activated_at: datetime | None = None

            if live_quote is not None:
                if signal.entry_min <= live_quote <= signal.entry_max:
                    activated_at = current
                elif (
                    current - signal.generated_at.astimezone(UTC)
                    if signal.generated_at.tzinfo
                    else current - signal.generated_at.replace(tzinfo=UTC)
                ) <= timedelta(minutes=20):
                    if (
                        signal.direction == "SELL"
                        and signal.entry_min - tolerance
                        <= live_quote
                        <= signal.entry_max
                    ) or (
                        signal.direction == "BUY"
                        and signal.entry_min
                        <= live_quote
                        <= signal.entry_max + tolerance
                    ):
                        activated_at = current

            if activated_at is None:
                continue

            html_text = (
                "<b>PRICE OBSERVATION — NO EXECUTION CONFIRMED</b>\n"
                f"{escape(symbol)} {escape(signal.direction)}: quote "
                f"{escape(str(live_quote))} near planned entry "
                f"{escape(str(entry_price_val))}."
            )
            for chat_id, orig_msg_id in chat_reply_ids.items():
                res = self._delivery.deliver(
                    session,
                    NotificationTask(
                        event_key=f"price-observation:{signal.id}:{chat_id}",
                        event_type="PRICE_OBSERVATION",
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
    def _quote(
        symbol: str,
        quotes: Mapping[str, tuple[Decimal, Decimal, Decimal]] | None,
        bid: Decimal | None,
        ask: Decimal | None,
    ) -> tuple[Decimal | None, Decimal | None, Decimal]:
        if quotes is None and symbol == "XAUUSD":
            return bid, ask, Decimal("5")
        if quotes is not None and symbol in quotes:
            return quotes[symbol]
        return None, None, Decimal("0")

    @staticmethod
    def _compute_weighted_pips(
        direction: str,
        entry_price: Decimal,
        exits: Sequence[TradeExit],
        *,
        fallback_exit: Decimal,
        symbol: str = "XAUUSD",
    ) -> Decimal:
        if not exits:
            return calculate_pips(direction, entry_price, fallback_exit, symbol=symbol)
        total = Decimal("0")
        for ex in exits:
            total += (
                calculate_pips(direction, entry_price, ex.price, symbol=symbol)
                * ex.allocation
            )
        return total.quantize(Decimal("0.1"))

    @staticmethod
    def _resolve_result_label(outcome: str, exits: Sequence[TradeExit]) -> str:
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
