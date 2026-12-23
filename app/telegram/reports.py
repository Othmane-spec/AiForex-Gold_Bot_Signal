"""Daily and weekly XAUUSD performance report generators and scheduler."""

import logging
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.entities import PerformanceTrade, Signal, TradeExit
from app.telegram.delivery import (
    NotificationDeliveryManager,
    NotificationPreferenceRepository,
    NotificationTask,
)
from app.telegram.formatter import TelegramMessageFormatter
from app.telegram.pips import (
    calculate_pips,
    local_day_utc_bounds,
    local_week_utc_bounds,
    resolve_timezone,
)
from app.telegram.types import DailyReportData, WeeklyReportData

logger = logging.getLogger(__name__)

_COMPLETED_OUTCOMES = {"WIN", "LOSS", "BREAK_EVEN", "PARTIAL_WIN"}
_WEEKDAY_MAP = {
    "MONDAY": 0,
    "TUESDAY": 1,
    "WEDNESDAY": 2,
    "THURSDAY": 3,
    "FRIDAY": 4,
    "SATURDAY": 5,
    "SUNDAY": 6,
}


def _trade_pips(session: Session, trade: PerformanceTrade, signal: Signal) -> Decimal:
    """Calculate realized net pips for one completed trade without double-counting."""
    entry_price = trade.entry_price or (
        signal.entry_max if signal.direction == "BUY" else signal.entry_min
    )
    exits = session.scalars(
        select(TradeExit).where(TradeExit.performance_trade_id == trade.id)
    ).all()
    if exits:
        total = Decimal("0")
        for ex in exits:
            total += (
                calculate_pips(signal.direction, entry_price, ex.price) * ex.allocation
            )
        return total.quantize(Decimal("0.1"))

    # Fallback using realized_r and risk distance when no partial exits exist
    risk_pips = abs(calculate_pips(signal.direction, entry_price, signal.stop_loss))
    if trade.realized_r is not None and risk_pips > 0:
        return (trade.realized_r * risk_pips).quantize(Decimal("0.1"))
    return Decimal("0")


def _ai_signal_counts(
    session: Session, start_utc: datetime, end_utc: datetime
) -> tuple[int, int, int]:
    """Return (generated, approved, rejected) counts for the UTC window."""
    rows = session.execute(
        select(Signal.status, func.count(Signal.id))
        .where(
            Signal.generated_at >= start_utc,
            Signal.generated_at < end_utc,
        )
        .group_by(Signal.status)
    ).all()
    total = 0
    rejected = 0
    for status, cnt in rows:
        total += int(cnt)
        if status == "REJECTED":
            rejected += int(cnt)
    approved = total - rejected
    return total, approved, rejected


class DailyReportService:
    """Compute accurate daily XAUUSD statistics from persisted DB trades."""

    def build_report(
        self,
        session: Session,
        *,
        report_date: date | None = None,
        timezone_name: str = "Africa/Casablanca",
    ) -> DailyReportData:
        tz = resolve_timezone(timezone_name)
        target_date = report_date or datetime.now(tz).date()
        start_utc, end_utc = local_day_utc_bounds(target_date, timezone_name)

        rows = session.execute(
            select(PerformanceTrade, Signal)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(
                Signal.status != "REJECTED",
                PerformanceTrade.status == "CLOSED",
                PerformanceTrade.source == "SIMULATED",
                PerformanceTrade.outcome.in_(_COMPLETED_OUTCOMES),
                PerformanceTrade.closed_at >= start_utc,
                PerformanceTrade.closed_at < end_utc,
            )
            .order_by(PerformanceTrade.closed_at.asc())
        ).all()

        pips_list: list[Decimal] = []
        winning = 0
        losing = 0
        break_even = 0
        financial_pnl = Decimal("0")
        rr_values: list[Decimal] = []

        for trade, signal in rows:
            pips = _trade_pips(session, trade, signal)
            pips_list.append(pips)
            if trade.outcome in {"WIN", "PARTIAL_WIN"} and pips > 0:
                winning += 1
            elif trade.outcome == "LOSS" or pips < 0:
                losing += 1
            else:
                break_even += 1
            if trade.realized_pnl is not None:
                financial_pnl += trade.realized_pnl
            if trade.realized_r is not None:
                rr_values.append(abs(trade.realized_r))

        total = len(rows)
        total_profit_pips = sum((p for p in pips_list if p > 0), Decimal("0"))
        total_loss_pips = abs(sum((p for p in pips_list if p < 0), Decimal("0")))
        net_pips = sum(pips_list, Decimal("0"))
        win_rate = (
            (Decimal(winning) / Decimal(total) * Decimal("100")).quantize(
                Decimal("0.01")
            )
            if total
            else Decimal("0.00")
        )
        avg_rr = (
            (sum(rr_values, Decimal("0")) / Decimal(len(rr_values))).quantize(
                Decimal("0.01")
            )
            if rr_values
            else Decimal("0.00")
        )
        best = max(pips_list, default=Decimal("0"))
        worst = min(pips_list, default=Decimal("0"))
        generated, approved, rejected = _ai_signal_counts(session, start_utc, end_utc)

        return DailyReportData(
            report_date=target_date,
            timezone_name=timezone_name,
            winning_trades=winning,
            losing_trades=losing,
            break_even_trades=break_even,
            total_trades=total,
            total_profit_pips=total_profit_pips,
            total_loss_pips=total_loss_pips,
            net_pips=net_pips,
            win_rate=win_rate,
            average_rr=avg_rr,
            financial_pnl=financial_pnl,
            best_trade_pips=best,
            worst_trade_pips=worst,
            signals_generated=generated,
            signals_approved=approved,
            signals_rejected=rejected,
        )


class WeeklyReportService:
    """Compute accurate weekly XAUUSD statistics from persisted DB trades."""

    def build_report(
        self,
        session: Session,
        *,
        anchor_date: date | None = None,
        timezone_name: str = "Africa/Casablanca",
    ) -> WeeklyReportData:
        tz = resolve_timezone(timezone_name)
        target_anchor = anchor_date or datetime.now(tz).date()
        monday, friday, start_utc, end_utc = local_week_utc_bounds(
            target_anchor, timezone_name
        )

        rows = session.execute(
            select(PerformanceTrade, Signal)
            .join(Signal, Signal.id == PerformanceTrade.signal_id)
            .where(
                Signal.status != "REJECTED",
                PerformanceTrade.status == "CLOSED",
                PerformanceTrade.source == "SIMULATED",
                PerformanceTrade.outcome.in_(_COMPLETED_OUTCOMES),
                PerformanceTrade.closed_at >= start_utc,
                PerformanceTrade.closed_at < end_utc,
            )
            .order_by(PerformanceTrade.closed_at.asc())
        ).all()

        pips_list: list[Decimal] = []
        win_pips: list[Decimal] = []
        loss_pips: list[Decimal] = []
        winning = 0
        losing = 0
        break_even = 0
        financial_pnl = Decimal("0")
        rr_values: list[Decimal] = []

        # Drawdown calculation in R / equity %
        cum_pnl = Decimal("0")
        peak_pnl = Decimal("0")
        max_dd = Decimal("0")
        base_equity = Decimal("10000")

        for trade, signal in rows:
            pips = _trade_pips(session, trade, signal)
            pips_list.append(pips)
            if trade.outcome in {"WIN", "PARTIAL_WIN"} and pips > 0:
                winning += 1
                win_pips.append(pips)
            elif trade.outcome == "LOSS" or pips < 0:
                losing += 1
                loss_pips.append(abs(pips))
            else:
                break_even += 1
            if trade.realized_pnl is not None:
                financial_pnl += trade.realized_pnl
                cum_pnl += trade.realized_pnl
                peak_pnl = max(peak_pnl, cum_pnl)
                max_dd = max(max_dd, peak_pnl - cum_pnl)
            if trade.realized_r is not None:
                rr_values.append(abs(trade.realized_r))

        total = len(rows)
        gross_profit = sum(win_pips, Decimal("0"))
        gross_loss = sum(loss_pips, Decimal("0"))
        net_pips = sum(pips_list, Decimal("0"))
        win_rate = (
            (Decimal(winning) / Decimal(total) * Decimal("100")).quantize(
                Decimal("0.01")
            )
            if total
            else Decimal("0.00")
        )
        avg_profit = (
            (gross_profit / Decimal(len(win_pips))).quantize(Decimal("0.1"))
            if win_pips
            else Decimal("0.0")
        )
        avg_loss = (
            (gross_loss / Decimal(len(loss_pips))).quantize(Decimal("0.1"))
            if loss_pips
            else Decimal("0.0")
        )
        avg_rr = (
            (sum(rr_values, Decimal("0")) / Decimal(len(rr_values))).quantize(
                Decimal("0.01")
            )
            if rr_values
            else Decimal("0.00")
        )
        max_dd_pct = (max_dd / base_equity * Decimal("100")).quantize(Decimal("0.01"))
        generated, approved, rejected = _ai_signal_counts(session, start_utc, end_utc)
        approval_rate = (
            (Decimal(approved) / Decimal(generated) * Decimal("100")).quantize(
                Decimal("0.01")
            )
            if generated
            else Decimal("0.00")
        )

        return WeeklyReportData(
            start_date=monday,
            end_date=friday,
            timezone_name=timezone_name,
            total_trades=total,
            winning_trades=winning,
            losing_trades=losing,
            break_even_trades=break_even,
            win_rate=win_rate,
            gross_profit_pips=gross_profit,
            gross_loss_pips=gross_loss,
            net_pips=net_pips,
            financial_pnl=financial_pnl,
            avg_profit_pips=avg_profit,
            avg_loss_pips=avg_loss,
            best_trade_pips=max(pips_list, default=Decimal("0")),
            worst_trade_pips=min(pips_list, default=Decimal("0")),
            average_rr=avg_rr,
            max_drawdown_pct=max_dd_pct,
            signals_generated=generated,
            signals_approved=approved,
            signals_rejected=rejected,
            approval_rate=approval_rate,
        )


class NotificationScheduler:
    """Schedule automated daily and weekly reports respecting timezone."""

    def __init__(
        self,
        delivery_manager: NotificationDeliveryManager,
        chat_ids: Iterable[int],
        *,
        pref_repo: NotificationPreferenceRepository | None = None,
        daily_service: DailyReportService | None = None,
        weekly_service: WeeklyReportService | None = None,
    ) -> None:
        self._delivery = delivery_manager
        self._chat_ids = tuple(chat_ids)
        self._pref_repo = pref_repo or NotificationPreferenceRepository()
        self._daily_service = daily_service or DailyReportService()
        self._weekly_service = weekly_service or WeeklyReportService()

    @staticmethod
    def _parse_hhmm(raw: str) -> time:
        hh, mm = raw.strip().split(":", 1)
        return time(hour=int(hh), minute=int(mm))

    def run_due_reports(self, session: Session, *, now: datetime | None = None) -> int:
        """Check configured daily and weekly schedules and deliver due reports once."""
        if not self._chat_ids:
            return 0
        current = now or datetime.now(UTC)
        pref = self._pref_repo.get_or_create(session)
        tz = resolve_timezone(pref.timezone)
        local_now = current.astimezone(tz)
        formatter = TelegramMessageFormatter(
            timezone_name=pref.timezone, language=pref.language
        )
        sent = 0

        # 1. Daily report check
        if pref.enable_daily_report:
            target_time = self._parse_hhmm(pref.daily_report_time)
            if local_now.time() >= target_time:
                daily = self._daily_service.build_report(
                    session, report_date=local_now.date(), timezone_name=pref.timezone
                )
                html_text = formatter.format_daily_report(daily)
                for chat_id in self._chat_ids:
                    res = self._delivery.deliver(
                        session,
                        NotificationTask(
                            event_key=f"daily-report:{daily.report_date.isoformat()}:{chat_id}",
                            event_type="DAILY_REPORT",
                            chat_id=chat_id,
                            html_text=html_text,
                            include_logo=True,
                        ),
                        pref=pref,
                        now=current,
                    )
                    if res == "SENT":
                        sent += 1

        # 2. Weekly report check
        if pref.enable_weekly_report:
            target_weekday = _WEEKDAY_MAP.get(pref.weekly_report_day.upper(), 4)
            target_time = self._parse_hhmm(pref.weekly_report_time)
            if (
                local_now.weekday() == target_weekday
                and local_now.time() >= target_time
            ):
                weekly = self._weekly_service.build_report(
                    session, anchor_date=local_now.date(), timezone_name=pref.timezone
                )
                iso_year, iso_week, _ = local_now.date().isocalendar()
                html_text = formatter.format_weekly_report(weekly)
                for chat_id in self._chat_ids:
                    res = self._delivery.deliver(
                        session,
                        NotificationTask(
                            event_key=f"weekly-report:{iso_year}-W{iso_week:02d}:{chat_id}",
                            event_type="WEEKLY_REPORT",
                            chat_id=chat_id,
                            html_text=html_text,
                            include_logo=True,
                        ),
                        pref=pref,
                        now=current,
                    )
                    if res == "SENT":
                        sent += 1

        return sent
