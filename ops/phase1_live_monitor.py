"""Bounded MT5 demo-only integration monitor; writes only to local SQLite.

Run from the same Windows desktop session as MT5. No signal worker, external
notifications, Supabase writes or order execution. Stops after the last cycle.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import MetaTrader5 as mt5
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models.base import Base
from app.database.models.entities import MarketCandle
from app.market_data.data_validator import DataValidator
from app.market_data.decision_quality import validate_decision_frames
from app.market_data.mt5_connector import MetaTrader5Connector
from app.market_data.repository import MarketDataRepository
from app.market_data.runner import MarketDataProcess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("cycles", nargs="+", type=datetime.fromisoformat)
    args = parser.parse_args()
    if not all(x.utcoffset() == timedelta(0) for x in args.cycles):
        parser.error("UTC cycle timestamps required")
    if sorted(set(args.cycles)) != args.cycles:
        parser.error("cycles must be unique and sorted")
    args.folder.mkdir(parents=True, exist_ok=False)
    report_path = args.folder / "report.json"
    report = {
        "status": "WAITING_FOR_MARKET",
        "started_utc": datetime.now(UTC).isoformat(),
        "planned_utc": [x.isoformat() for x in args.cycles],
        "cycles": [],
        "production_writes": False,
        "signal_worker": False,
    }

    def save():
        tmp = report_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=2), encoding="utf-8")
        tmp.replace(report_path)

    save()
    settings = get_settings()
    report["decision_window_seconds"] = settings.market_data_decision_window_seconds
    save()
    url = f"sqlite:///{(args.folder / 'local-market.db').resolve().as_posix()}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    try:
        for boundary in args.cycles:
            result = {"boundary_utc": boundary.isoformat(), "attempts": []}
            report["cycles"].append(result)
            report["status"] = "WAITING_FOR_BOUNDARY"
            save()
            while datetime.now(UTC) < boundary + timedelta(seconds=5):
                time.sleep(
                    min(
                        5,
                        max(
                            0.1,
                            (
                                boundary + timedelta(seconds=5) - datetime.now(UTC)
                            ).total_seconds(),
                        ),
                    )
                )
            deadline = boundary + timedelta(
                seconds=settings.market_data_decision_window_seconds
            )
            result["deadline_utc"] = deadline.isoformat()
            result["observed_utc"] = datetime.now(UTC).isoformat()
            if datetime.now(UTC) >= deadline:
                result["failure_reason"] = "MISSED_SLA_WINDOW_BEFORE_ATTEMPT"
            save()
            while datetime.now(UTC) < deadline:
                attempt = {"started_utc": datetime.now(UTC).isoformat()}
                result["attempts"].append(attempt)
                save()
                try:
                    ok = (
                        mt5.initialize(settings.mt5_path, timeout=10000)
                        if settings.mt5_path
                        else mt5.initialize(timeout=10000)
                    )
                    if not ok:
                        attempt["mt5_error_code"] = mt5.last_error()[0]
                        raise RuntimeError("MT5 IPC unavailable")
                    account, terminal = mt5.account_info(), mt5.terminal_info()
                    if (
                        not account
                        or not terminal
                        or not terminal.connected
                        or account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO
                    ):
                        raise RuntimeError("Connected demo account required")
                    symbol = settings.get_mt5_symbol_mappings()["XAUUSD"]
                    gateway = MetaTrader5Connector(
                        settings.mt5_path,
                        require_known_offset=True,
                        broker_utc_offset_hours=settings.mt5_broker_utc_offset_hours,
                    )
                    gateway._mt5 = mt5
                    gateway._connected = True
                    tick = gateway.get_tick(symbol)
                    DataValidator(
                        settings.market_data_max_tick_age_seconds
                    ).validate_tick(tick)
                    process = MarketDataProcess(
                        gateway, {"XAUUSD": symbol}, url, lookback_candles=200
                    )
                    current = datetime.now(UTC)
                    h = process.collect_timeframe("H1", now=current)
                    m = process.collect_timeframe("M15", now=current)
                    with Session(engine) as session:
                        repo = MarketDataRepository(session)
                        record = repo.get_symbol("XAUUSD")
                        assert record is not None
                        h1 = repo.get_candles_dataframe(record.id, "H1", limit=250)
                        m15 = repo.get_candles_dataframe(record.id, "M15", limit=250)
                        validate_decision_frames("XAUUSD", h1, m15, current)
                        n = session.scalar(
                            select(func.count()).select_from(MarketCandle)
                        )
                    # Identical repeat against the same cutoff, using real MT5.
                    process.collect_timeframe("H1", now=current)
                    process.collect_timeframe("M15", now=current)
                    with Session(engine) as session:
                        assert n == session.scalar(
                            select(func.count()).select_from(MarketCandle)
                        )
                    finished = datetime.now(UTC)
                    if finished >= deadline:
                        raise RuntimeError("decision SLA exceeded")
                    attempt.update(
                        status="PASS",
                        H1=h,
                        M15=m,
                        local_rows=n,
                        last_H1=str(h1.index[-1]),
                        last_M15=str(m15.index[-1]),
                        seconds_after_boundary=(finished - boundary).total_seconds(),
                        tick_utc=tick.timestamp.isoformat(),
                        idempotence=True,
                    )
                    result["status"] = "PASS"
                    save()
                    break
                except Exception as exc:
                    attempt.update(
                        status="FAIL",
                        error=type(exc).__name__,
                        finished_utc=datetime.now(UTC).isoformat(),
                    )
                    save()
                    time.sleep(5)
                finally:
                    mt5.shutdown()
            else:
                result["status"] = "FAIL"
                result.setdefault("failure_reason", "NO_SUCCESS_BEFORE_DEADLINE")
                save()
        report["status"] = (
            "LIVE_CYCLES_PASS"
            if all(r.get("status") == "PASS" for r in report["cycles"])
            else "LIVE_CYCLES_FAILED"
        )
    finally:
        report["finished_utc"] = datetime.now(UTC).isoformat()
        save()
        engine.dispose()


if __name__ == "__main__":
    main()
