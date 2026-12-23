"""Read-only phase 1 demo probe, run in the same Windows session as MT5.

Run from project root: python -m ops.phase1_mt5_probe
Never places orders or writes to Supabase. Exports public market observations only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import MetaTrader5 as mt5
import pandas as pd
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.market_data.candle_collector import CandleCollector
from app.market_data.data_validator import DataValidator
from app.market_data.decision_quality import validate_decision_frames
from app.market_data.errors import MarketDataError
from app.market_data.mt5_connector import MetaTrader5Connector

FIELDS = ("open", "high", "low", "close", "tick_volume", "spread")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"rows": 0}
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return {"rows": len(rows), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def compare(
    raw: dict[str, list[dict[str, Any]]], reference: list[dict[str, Any]], offset: int
) -> dict[str, Any]:
    """Compare by exact time and OHLC; never silently realign historical data."""
    result: dict[str, Any] = {}
    for tf, rows in raw.items():
        indexed = {int(row["raw_epoch"]): row for row in rows}
        db_rows = [r for r in reference if r["timeframe"] == tf]
        paired = mismatched = volume_mismatch = 0
        missing = []
        for db in db_rows:
            timestamp = int(db["open_time"].timestamp())
            row = indexed.get(timestamp + offset)
            if row is None:
                missing.append(db["open_time"].isoformat())
                continue
            paired += 1
            if any(Decimal(str(row[f])) != Decimal(str(db[f])) for f in FIELDS[:4]):
                mismatched += 1
            if int(row["tick_volume"]) != int(db["tick_volume"]):
                volume_mismatch += 1
        result[tf] = {
            "reference_rows": len(db_rows),
            "matched_timestamp": paired,
            "ohlc_mismatches": mismatched,
            "volume_mismatches": volume_mismatch,
            "missing_timestamp": len(missing),
            "missing_examples": missing[:10],
            "offset_note": "current observed offset only; historical DST not certified",
        }
    return result


def main() -> int:
    settings = get_settings()
    now = datetime.now(UTC)
    folder = Path("data/replay") / f"phase1_{now:%Y%m%dT%H%M%S%fZ}"
    folder.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "started_utc": now.isoformat(),
        "mt5_package": mt5.__version__,
        "status": "BLOCKED",
        "read_only": True,
    }
    print(f"Phase 1 output: {folder}", flush=True)
    try:
        start = time.monotonic()
        ok = (
            mt5.initialize(settings.mt5_path, timeout=10000)
            if settings.mt5_path
            else mt5.initialize(timeout=10000)
        )
        report["ipc_seconds"] = round(time.monotonic() - start, 3)
        if not ok:
            report["blocker"] = f"MT5 initialize failed: {mt5.last_error()[0]}"
            return 2
        terminal = mt5.terminal_info()
        account = mt5.account_info()
        report["connected"] = bool(terminal and terminal.connected)
        report["demo"] = bool(
            account and account.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO
        )
        if not report["connected"] or not report["demo"]:
            report["blocker"] = (
                "Connected demo account required; no market read performed"
            )
            return 2
        symbol = settings.get_mt5_symbol_mappings().get("XAUUSD")
        if not symbol:
            report["blocker"] = "XAUUSD mapping absent"
            return 2
        spec = mt5.symbol_info(symbol)
        if spec is None:
            report["blocker"] = "Mapped symbol unavailable"
            return 2
        report["symbol"] = symbol
        report["specification"] = {
            k: getattr(spec, k)
            for k in (
                "point",
                "trade_tick_size",
                "trade_tick_value",
                "trade_tick_value_profit",
                "trade_tick_value_loss",
                "trade_contract_size",
                "volume_min",
                "volume_max",
                "volume_step",
                "currency_profit",
                "digits",
            )
        }
        report["account_currency"] = account.currency
        # A fresh offset is a current observation, never a DST history oracle.
        samples = []
        for _ in range(4):
            tick = mt5.symbol_info_tick(symbol)
            observed = datetime.now(UTC)
            if tick is not None:
                diff = tick.time_msc / 1000 - observed.timestamp()
                offset = round(diff / 3600) * 3600
                samples.append(
                    {
                        "observed_utc": observed.isoformat(),
                        "raw_tick_epoch_ms": tick.time_msc,
                        "offset_candidate_seconds": offset,
                        "corrected_age_seconds": round(offset - diff, 3),
                        "bid": tick.bid,
                        "ask": tick.ask,
                    }
                )
            time.sleep(1)
        report["tick_samples"] = samples
        offsets = {s["offset_candidate_seconds"] for s in samples}
        if (
            len(samples) != 4
            or len(offsets) != 1
            or len({s["raw_tick_epoch_ms"] for s in samples}) < 2
            or any(
                not -1
                <= s["corrected_age_seconds"]
                <= settings.market_data_max_tick_age_seconds
                for s in samples
            )
        ):
            report["blocker"] = (
                "Tick offset/freshness not demonstrated; rerun during active quotes"
            )
            return 2
        offset = offsets.pop()
        if not -12 * 3600 <= offset <= 14 * 3600:
            report["blocker"] = "Offset outside supported range"
            return 2
        report["observed_offset_seconds"] = offset
        report["configured_offset_hours"] = settings.mt5_broker_utc_offset_hours
        raw: dict[str, list[dict[str, Any]]] = {}
        report["exports"] = {}
        cutoff = datetime.now(UTC)
        for tf in ("H1", "M15"):
            start = time.monotonic()
            rates = mt5.copy_rates_from_pos(
                symbol, getattr(mt5, f"TIMEFRAME_{tf}"), 0, 7000
            )
            elapsed = time.monotonic() - start
            if rates is None or len(rates) == 0:
                report["blocker"] = f"Raw {tf} download unavailable"
                return 2
            # Preserve even the forming bar in the raw file, labelled by epoch only.
            raw[tf] = [
                {"raw_epoch": int(row["time"]), **{f: row[f].item() for f in FIELDS}}
                for row in rates
            ]
            report["exports"][tf] = write_csv(folder / f"mt5_raw_{tf}.csv", raw[tf])
            report["exports"][tf]["fetch_seconds"] = round(elapsed, 4)
        # Reuse the production adapter, but only after confirming the demo account.
        connector = MetaTrader5Connector(
            settings.mt5_path,
            require_known_offset=True,
            broker_utc_offset_hours=settings.mt5_broker_utc_offset_hours,
        )
        connector._mt5 = mt5
        connector._connected = True
        report["adapter"] = {}
        try:
            attempts = []
            for attempt in range(3):
                try:
                    t = connector.get_tick(symbol)
                    DataValidator(
                        settings.market_data_max_tick_age_seconds
                    ).validate_tick(t)
                    attempts.append("PASS")
                    break
                except MarketDataError as exc:
                    attempts.append(str(exc))
                    if attempt == 2:
                        raise
                    time.sleep(1)
                finally:
                    report["adapter"]["tick_attempts"] = attempts
            report["adapter"]["tick"] = "PASS"
            normalized = {}
            for tf in ("H1", "M15"):
                rows = connector.get_rates(
                    symbol, tf, cutoff - timedelta(days=25), cutoff
                )
                candles = CandleCollector.normalize(rows, "XAUUSD", tf, now=cutoff)
                completed = [c for c in candles if c.is_complete][-250:]
                normalized[tf] = pd.DataFrame(
                    [
                        {f: float(getattr(c, f)) for f in FIELDS[:4]}
                        | {
                            "tick_volume": c.tick_volume,
                            "is_complete": c.is_complete,
                        }
                        for c in completed
                    ],
                    index=pd.DatetimeIndex([c.open_time for c in completed]),
                )
                report["adapter"][tf] = {
                    "complete": len(completed),
                    "last_utc": completed[-1].open_time.isoformat()
                    if completed
                    else None,
                }
            validate_decision_frames(
                "XAUUSD", normalized["H1"], normalized["M15"], cutoff
            )
            report["adapter"]["decision_frames"] = "PASS"
        except (MarketDataError, ValueError) as exc:
            report["adapter"]["decision_frames"] = f"BLOCKED: {exc}"
        # Optional read-only database comparison; no credentials in artifacts.
        try:
            engine = create_engine(settings.require_database_url(), pool_pre_ping=True)
            try:
                if engine.dialect.name != "postgresql":
                    raise ValueError("PostgreSQL reference required")
                with engine.begin() as conn:
                    conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                    reference = [
                        dict(row)
                        for row in conn.execute(
                            text("""
                        SELECT c.timeframe,c.open_time,c.open,c.high,c.low,c.close,
                               c.tick_volume,c.spread,c.is_complete
                        FROM market_candles c JOIN symbols s ON s.id=c.symbol_id
                        WHERE s.canonical_name='XAUUSD' AND c.is_complete
                        ORDER BY c.timeframe,c.open_time
                    """)
                        ).mappings()
                    ]
            finally:
                engine.dispose()
            report["reference"] = write_csv(
                folder / "supabase_reference.csv", reference
            )
            report["comparison"] = compare(raw, reference, offset)
        except Exception as exc:
            report["reference_error"] = type(exc).__name__
        report["status"] = "EVIDENCE_COLLECTED_NOT_GATE_PASS"
        return 0
    except Exception as exc:
        report["blocker"] = type(exc).__name__
        return 2
    finally:
        mt5.shutdown()
        (folder / "manifest.json").write_text(
            json.dumps(report, indent=2, default=str), encoding="utf-8"
        )
        print(json.dumps(report, indent=2, default=str), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
