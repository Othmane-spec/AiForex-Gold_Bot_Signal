"""Centralized Telegram HTML message formatter for XAUUSD notifications."""

from datetime import datetime
from decimal import Decimal
from html import escape

from app.telegram.pips import format_currency, format_pips, resolve_timezone
from app.telegram.types import (
    DailyReportData,
    SignalNotification,
    TradeCompletedEvent,
    TradeLiveEvent,
    TradeProgressEvent,
    WeeklyReportData,
)

SEPARATOR = "━━━━━━━━━━━━━━━━━━"


class TelegramMessageFormatter:
    """Format all XAUUSD Telegram notifications with consistent HTML branding."""

    def __init__(
        self, timezone_name: str = "Africa/Casablanca", language: str = "en"
    ) -> None:
        self._timezone_name = timezone_name
        self._language = language.lower().strip() or "en"

    def _fmt_dt(self, dt: datetime) -> str:
        tz = resolve_timezone(self._timezone_name)
        local = dt.astimezone(tz)
        return local.strftime("%Y-%m-%d %H:%M %Z")

    @staticmethod
    def _fmt_price(value: Decimal | None) -> str:
        if value is None:
            return "N/A"
        return f"{value:.2f}"

    def format_new_signal(self, signal: SignalNotification) -> str:
        """Format a new validated XAUUSD trading signal."""
        dir_upper = signal.direction.upper()
        dir_icon = "🟢" if dir_upper == "BUY" else "🔴"
        entry_price = signal.entry_max if dir_upper == "BUY" else signal.entry_min

        def plan_price(value: Decimal | None) -> str:
            if signal.simulation_plan_version and value is not None:
                return format(value.quantize(Decimal("0.0000000001")).normalize(), "f")
            return self._fmt_price(value)

        targets = (signal.take_profit_1, signal.take_profit_2, signal.take_profit_3)
        if all(value is None for value in targets):
            targets = (signal.take_profit, None, None)
        target_lines = "".join(
            f"Take Profit {index}: <code>{plan_price(value)}</code>\n"
            for index, value in enumerate(targets, 1)
            if value is not None
        )
        conf_str = (
            f"{signal.confidence_score}%"
            if signal.confidence_score is not None
            else "N/A"
        )
        strategy_line = (
            f"🧭 Strategy: <b>{escape(signal.strategy_name.replace('_', ' '))}</b>\n"
            if signal.strategy_name
            else ""
        )
        session_line = (
            f"🌐 Session: {escape(signal.trading_session)}\n"
            if signal.trading_session
            else ""
        )
        validation_labels = {
            "DETERMINISTIC_ONLY": "Strategy and risk checks",
            "SINGLE_AI": "Strategy, risk checks and one AI model",
            "DUAL_AI": "Strategy, risk checks and two AI models",
        }
        validation = validation_labels.get(signal.validation_mode or "")
        validation_line = f"🧠 Validation: <b>{validation}</b>\n" if validation else ""
        reasons_block = ""
        if signal.reasons:
            escaped_reasons = "\n".join(f"• {escape(r)}" for r in signal.reasons[:3])
            reasons_block = f"\n{SEPARATOR}\n<b>📋 CONFLUENCE</b>\n{escaped_reasons}\n"

        risk_plan_line = ""
        if signal.net_weighted_rr is not None:
            risk_plan_line = (
                f"Weighted net RR (estimated): <b>1:{signal.net_weighted_rr:.3f}</b>\n"
                f"Weighted gross return: {signal.gross_weighted_r:.3f}R\n"
                if signal.gross_weighted_r is not None
                else ""
            )
        management = ""
        if signal.simulation_plan_version:
            notes = "\n".join(escape(note) for note in signal.trade_management_notes)
            management = (
                f"\nPlan: {escape(signal.simulation_plan_version)} — price touch"
                f"\nEntry expiry: {escape(self._fmt_dt(signal.expires_at))}"
                f"\n{notes}\nSimulation uses estimated costs. "
                "Fills are not broker executions.\n"
            )
        return (
            f"🟡 <b>{escape(signal.symbol)} – NEW TRADING SIGNAL</b>\n\n"
            f"{dir_icon} Direction: <b>{escape(dir_upper)}</b>\n"
            f"💰 Entry: <code>{plan_price(entry_price)}</code>\n"
            f"{target_lines}"
            f"🛑 Stop Loss: <code>{plan_price(signal.stop_loss)}</code>\n\n"
            f"{SEPARATOR}\n"
            f"{strategy_line}"
            f"📊 Final target RR: <b>1:{signal.risk_reward}</b>\n"
            f"{risk_plan_line}"
            f"⏱ Timeframe: <b>{escape(signal.timeframe)}</b>\n"
            f"📊 Confluence: <b>{conf_str}</b>\n"
            f"{validation_line}"
            f"{session_line}"
            f"📅 Date: {escape(self._fmt_dt(signal.generated_at))}\n"
            f"{reasons_block}\n"
            f"{management}"
            f"⚡ Status: <b>ACTIVE</b>"
        )

    def format_trade_live(self, event: TradeLiveEvent) -> str:
        """Format the trade activation (live) notification."""
        dir_upper = event.direction.upper()
        dir_icon = "🟢" if dir_upper == "BUY" else "🔴"
        return (
            f"{dir_icon} <b>TRADE IS NOW LIVE</b>\n\n"
            f"🥇 <b>{escape(event.symbol)} – {escape(dir_upper)}</b>\n\n"
            f"💰 Entry Price: <code>{self._fmt_price(event.entry_price)}</code>\n"
            f"📍 Current Price: <code>{self._fmt_price(event.current_price)}</code>\n\n"
            f"📈 Floating Pips: <b>{escape(format_pips(event.floating_pips))}</b>\n"
            f"⏱ Duration: {escape(event.duration_text)}\n\n"
            f"⚡ Status: <b>POSITION ACTIVE</b>"
        )

    def format_trade_progress(self, event: TradeProgressEvent) -> str:
        """Format milestone events (TP1/TP2/TP3, BE, SL Modified, Partial Close)."""
        label_map = {
            "TP1_REACHED": "🎯 TAKE PROFIT 1 REACHED",
            "TP2_REACHED": "🎯 TAKE PROFIT 2 REACHED",
            "TP3_REACHED": "🏆 TAKE PROFIT 3 REACHED",
            "BREAK_EVEN": "🛡️ BREAK-EVEN ACTIVATED",
            "SL_MODIFIED": "🔧 STOP LOSS MODIFIED",
            "PARTIAL_CLOSE": "✂️ POSITION PARTIALLY CLOSED",
            "SL_REACHED": "🛑 STOP LOSS REACHED",
        }
        headline = label_map.get(
            event.event_label.upper(), f"📌 {escape(event.event_label)}"
        )
        targets_text = (
            ", ".join(escape(t) for t in event.remaining_targets)
            if event.remaining_targets
            else "None (Full Target Reached)"
        )
        notes_line = f"\n📝 Note: {escape(event.notes)}" if event.notes else ""
        return (
            f"<b>{headline}</b>\n\n"
            f"🥇 <b>{escape(event.symbol)} – {escape(event.direction.upper())}</b>\n\n"
            f"📍 Price: <code>{self._fmt_price(event.trigger_price)}</code>\n"
            f"📈 Realized Pips: <b>{escape(format_pips(event.realized_pips))}</b>\n"
            f"🎯 Remaining Targets: {targets_text}\n"
            f"📅 Time: {escape(self._fmt_dt(event.occurred_at))}"
            f"{notes_line}\n\n"
            f"⚡ Status: <b>{escape(event.position_status)}</b>"
        )

    def format_trade_completed(self, event: TradeCompletedEvent) -> str:
        """Format final trade completion summary."""
        outcome_upper = event.outcome.upper()
        if outcome_upper in {"WIN", "PARTIAL_WIN"}:
            outcome_line = "✅ Outcome: <b>WIN</b>"
        elif outcome_upper == "BREAK_EVEN":
            outcome_line = "⚖️ Outcome: <b>BREAK-EVEN</b>"
        else:
            outcome_line = "❌ Outcome: <b>LOSS</b>"

        return (
            f"🏁 <b>TRADE COMPLETED</b>\n\n"
            f"🥇 <b>{escape(event.symbol)} – {escape(event.direction.upper())}</b>\n\n"
            f"💰 Entry: <code>{self._fmt_price(event.entry_price)}</code>\n"
            f"🏁 Exit: <code>{self._fmt_price(event.exit_price)}</code>\n\n"
            f"🎯 Result: <b>{escape(event.result_label)}</b>\n\n"
            f"{SEPARATOR}\n"
            f"<b>📊 PERFORMANCE</b>\n"
            f"📈 Net Result: <b>{escape(format_pips(event.net_pips))} PIPS</b>\n"
            f"💵 Profit/Loss: <b>{escape(format_currency(event.financial_pnl))}</b>\n"
            f"⏱ Duration: {escape(event.duration_text)}\n\n"
            f"📊 Trade Status: <b>CLOSED</b>\n"
            f"{outcome_line}"
        )

    def format_daily_report(self, report: DailyReportData) -> str:
        """Format end-of-day XAUUSD performance report."""
        if report.net_pips > 0:
            day_status = "PROFITABLE DAY"
        elif report.net_pips < 0:
            day_status = "NEGATIVE DAY"
        else:
            day_status = "FLAT / BREAK-EVEN DAY"

        tz_escaped = escape(report.timezone_name)
        profit_pips = escape(format_pips(report.total_profit_pips))
        loss_pips = escape(format_pips(-abs(report.total_loss_pips)))
        net_pips = escape(format_pips(report.net_pips))
        pnl_text = escape(format_currency(report.financial_pnl))
        best_pips = escape(format_pips(report.best_trade_pips))
        worst_pips = escape(format_pips(report.worst_trade_pips))

        return (
            f"📊 <b>DAILY TRADING REPORT — SIMULATED</b>\n\n"
            f"🥇 <b>XAUUSD – Daily Summary</b>\n\n"
            f"📅 Date: {report.report_date.isoformat()} ({tz_escaped})\n\n"
            f"{SEPARATOR}\n\n"
            f"<b>📈 PERFORMANCE</b>\n\n"
            f"✅ Winning Trades: <b>{report.winning_trades}</b>\n"
            f"❌ Losing Trades: <b>{report.losing_trades}</b>\n"
            f"⚖️ Break-even: <b>{report.break_even_trades}</b>\n\n"
            f"📊 Total Trades: <b>{report.total_trades}</b>\n\n"
            f"<b>💰 NET PERFORMANCE</b>\n\n"
            f"🟢 Total Profit: <b>{profit_pips} PIPS</b>\n"
            f"🔴 Total Loss: <b>{loss_pips} PIPS</b>\n"
            f"🏆 Net Result: <b>{net_pips} PIPS</b>\n\n"
            f"📈 Win Rate: <b>{report.win_rate:.2f}%</b>\n"
            f"⚖️ Average Risk/Reward: <b>1:{report.average_rr:.2f}</b>\n"
            f"💵 Financial P/L: <b>{pnl_text}</b>\n\n"
            f"{SEPARATOR}\n\n"
            f"🏆 <b>BEST TRADE</b>\n{best_pips} PIPS\n\n"
            f"📉 <b>WORST TRADE</b>\n{worst_pips} PIPS\n\n"
            f"<b>🤖 AI PERFORMANCE</b>\n"
            f"Signals Generated: {report.signals_generated}\n"
            f"Signals Approved: {report.signals_approved}\n"
            f"Signals Rejected: {report.signals_rejected}\n\n"
            f"⚡ Daily Status: <b>{day_status}</b>"
        )

    def format_weekly_report(self, report: WeeklyReportData) -> str:
        """Format weekly Friday XAUUSD performance report."""
        if report.net_pips > 0:
            week_status = "PROFITABLE"
        elif report.net_pips < 0:
            week_status = "NEGATIVE"
        else:
            week_status = "BREAK-EVEN"

        period = f"{report.start_date.isoformat()} – {report.end_date.isoformat()}"
        gross_profit = escape(format_pips(report.gross_profit_pips))
        gross_loss = escape(format_pips(-abs(report.gross_loss_pips)))
        net_pips = escape(format_pips(report.net_pips))
        pnl_text = escape(format_currency(report.financial_pnl))
        avg_profit = escape(format_pips(report.avg_profit_pips))
        avg_loss = escape(format_pips(-abs(report.avg_loss_pips)))
        best_pips = escape(format_pips(report.best_trade_pips))
        worst_pips = escape(format_pips(report.worst_trade_pips))

        return (
            f"🏆 <b>WEEKLY TRADING REPORT — SIMULATED</b>\n\n"
            f"🥇 <b>XAUUSD – Weekly Performance</b>\n\n"
            f"📅 Period: {period}\n\n"
            f"{SEPARATOR}\n\n"
            f"<b>📊 TRADING STATISTICS</b>\n\n"
            f"Total Trades: <b>{report.total_trades}</b>\n"
            f"✅ Winning Trades: <b>{report.winning_trades}</b>\n"
            f"❌ Losing Trades: <b>{report.losing_trades}</b>\n"
            f"⚖️ Break-even: <b>{report.break_even_trades}</b>\n\n"
            f"📈 Win Rate: <b>{report.win_rate:.2f}%</b>\n\n"
            f"{SEPARATOR}\n\n"
            f"<b>💰 WEEKLY RESULTS</b>\n\n"
            f"🟢 Gross Profit: <b>{gross_profit} PIPS</b>\n"
            f"🔴 Gross Loss: <b>{gross_loss} PIPS</b>\n\n"
            f"🏆 NET RESULT: <b>{net_pips} PIPS</b>\n\n"
            f"💵 Financial P/L: <b>{pnl_text}</b>\n\n"
            f"{SEPARATOR}\n\n"
            f"<b>📊 ADDITIONAL METRICS</b>\n\n"
            f"Average Profit per Trade: <b>{avg_profit} PIPS</b>\n"
            f"Average Loss per Trade: <b>{avg_loss} PIPS</b>\n"
            f"Best Trade: <b>{best_pips} PIPS</b>\n"
            f"Worst Trade: <b>{worst_pips} PIPS</b>\n"
            f"Average Risk/Reward: <b>1:{report.average_rr:.2f}</b>\n"
            f"Maximum Drawdown: <b>{report.max_drawdown_pct:.2f}%</b>\n\n"
            f"<b>🤖 AI SYSTEM PERFORMANCE</b>\n\n"
            f"Total Signals Generated: {report.signals_generated}\n"
            f"Approved Signals: {report.signals_approved}\n"
            f"Rejected Signals: {report.signals_rejected}\n"
            f"Signal Approval Rate: <b>{report.approval_rate:.2f}%</b>\n\n"
            f"🏆 WEEKLY STATUS: <b>{week_status}</b>"
        )

    def format_test_notification(
        self, sent_at: datetime, brand_name: str = "XAUUSD Gold Signal Engine"
    ) -> str:
        """Format a test notification triggered from the dashboard."""
        return (
            f"🔔 <b>{escape(brand_name)} – TEST NOTIFICATION</b>\n\n"
            f"🥇 Instrument: <b>XAUUSD</b>\n"
            f"🕒 Local Time: {escape(self._fmt_dt(sent_at))}\n"
            f"🌐 Timezone: <code>{escape(self._timezone_name)}</code>\n\n"
            f"{SEPARATOR}\n"
            f"✅ Telegram HTML branding and delivery pipeline are operational."
        )
