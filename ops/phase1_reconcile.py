"""Scoped XAUUSD reconciliation. Prepare, inspect, then apply on the MT5 host.

No trade calls. Only market_candles is writable; all other tables are read-only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import MetaTrader5 as mt5
import pandas as pd
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.market_data.decision_quality import validate_decision_frames

ROOT = Path("data/replay")
SOURCE = ROOT / "phase1_20261221T170034720971Z"
START = datetime(2026, 12, 1, tzinfo=UTC)
FIELDS = ("open", "high", "low", "close", "tick_volume", "spread")
PROTECTED = (
    "signals",
    "signal_analyses",
    "ai_model_runs",
    "risk_assessments",
    "performance_trades",
    "trade_outcomes",
    "trade_exits",
    "user_executions",
    "market_indicators",
    "backtest_runs",
    "learning_datasets",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(folder, name, value):
    path = folder / name
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, default=str)
    return digest(path)


def key(row):
    return (row["timeframe"], datetime.fromisoformat(str(row["open_time"])))


def same(a, b):
    return (
        all(
            (a[f] is None and b[f] is None)
            or (
                a[f] is not None
                and b[f] is not None
                and Decimal(str(a[f])) == Decimal(str(b[f]))
            )
            for f in FIELDS
        )
        and a["is_complete"] == b["is_complete"]
    )


def snapshot(conn, sid):
    rows = conn.execute(
        text("SELECT c.* FROM market_candles c WHERE symbol_id=:sid ORDER BY id"),
        {"sid": sid},
    ).mappings()
    return [dict(row) for row in rows]


def signature(conn, table, sid=None):
    where = " WHERE symbol_id=:sid" if sid is not None else ""
    row = (
        conn.execute(
            text(
                f"SELECT count(*) AS n, md5(coalesce(string_agg("
                f"to_jsonb(t)::text, E'\\n' ORDER BY to_jsonb(t)::text),'')) AS hash "
                f"FROM {table} t{where}"
            ),
            {"sid": sid} if sid is not None else {},
        )
        .mappings()
        .one()
    )
    return dict(row)


def protected(conn):
    return {table: signature(conn, table) for table in PROTECTED}


def source_rows(folder):
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    assert manifest["demo"] and manifest["observed_offset_seconds"] == 7200
    assert manifest["adapter"]["decision_frames"] == "PASS"
    cutoff = datetime.fromisoformat(manifest["started_utc"])
    raw = {}
    for tf in ("H1", "M15"):
        path = SOURCE / f"mt5_raw_{tf}.csv"
        assert digest(path) == manifest["exports"][tf]["sha256"]
        with path.open(newline="", encoding="utf-8") as handle:
            raw[tf] = list(csv.DictReader(handle))
    # Extend only when the same demo terminal provides a closing-session tick
    # and all previously completed candles agree with the saved raw capture.
    settings = get_settings()
    now = datetime.now(UTC)
    close = datetime(2026, 12, 21, 21, tzinfo=UTC)
    extension = "prior live capture only"
    try:
        ok = (
            mt5.initialize(settings.mt5_path, timeout=10000)
            if settings.mt5_path
            else mt5.initialize(timeout=10000)
        )
        if ok:
            account, terminal = mt5.account_info(), mt5.terminal_info()
            symbol = settings.get_mt5_symbol_mappings()["XAUUSD"]
            tick = mt5.symbol_info_tick(symbol)
            if (
                account
                and terminal
                and terminal.connected
                and account.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO
                and tick
            ):
                tick_utc = datetime.fromtimestamp(tick.time - 7200, UTC)
                if close - timedelta(
                    minutes=15
                ) <= tick_utc <= close and close <= now < close + timedelta(hours=2):
                    fresh = {}
                    for tf in ("H1", "M15"):
                        rates = mt5.copy_rates_from_pos(
                            symbol, getattr(mt5, f"TIMEFRAME_{tf}"), 0, 7000
                        )
                        assert rates is not None and len(rates) == 7000
                        fresh[tf] = [
                            {
                                "raw_epoch": int(r["time"]),
                                **{f: r[f].item() for f in FIELDS},
                            }
                            for r in rates
                        ]
                        current = {int(r["raw_epoch"]): r for r in fresh[tf]}
                        interval = 3600 if tf == "H1" else 900
                        for r in raw[tf]:
                            epoch = int(r["raw_epoch"])
                            ts = datetime.fromtimestamp(epoch - 7200, UTC)
                            if (
                                START <= ts
                                and ts + timedelta(seconds=interval) <= cutoff
                            ):
                                assert epoch in current
                                assert all(
                                    Decimal(str(r[f]))
                                    == Decimal(str(current[epoch][f]))
                                    for f in FIELDS
                                )
                    raw = fresh
                    cutoff = close + timedelta(seconds=1)
                    extension = f"closing capture; last tick {tick_utc.isoformat()}"
    finally:
        mt5.shutdown()
    result = []
    frames = {}
    for tf, rows in raw.items():
        save(folder, f"raw_{tf}.json", rows)
        interval = timedelta(hours=1) if tf == "H1" else timedelta(minutes=15)
        selected = []
        for row in rows:
            ts = datetime.fromtimestamp(int(row["raw_epoch"]) - 7200, UTC)
            if START <= ts and ts + interval <= cutoff:
                selected.append(
                    {
                        "timeframe": tf,
                        "open_time": ts.isoformat(),
                        **{f: str(row[f]) for f in FIELDS},
                        "is_complete": True,
                    }
                )
        frame = pd.DataFrame(selected)
        frame.index = pd.to_datetime(frame["open_time"], utc=True)
        for f in FIELDS:
            frame[f] = pd.to_numeric(frame[f])
        frames[tf] = frame
        result.extend(selected)
    validate_decision_frames("XAUUSD", frames["H1"], frames["M15"], cutoff)
    for ts, hour in frames["H1"].iterrows():
        quarters = frames["M15"].loc[ts : ts + timedelta(minutes=45)]
        assert len(quarters) == 4
        assert int(hour["tick_volume"]) == int(quarters["tick_volume"].sum())
    return result, cutoff, extension


def diff(before, candidate, cutoff):
    active = {
        key(r): r
        for r in before
        if START <= key(r)[1] < cutoff.replace(second=0, microsecond=0)
        and key(r)[0] in ("H1", "M15")
    }
    # Scope ends at the last COMPLETED broker opening in each timeframe.
    limits = {
        tf: max(key(r)[1] for r in candidate if r["timeframe"] == tf)
        for tf in ("H1", "M15")
    }
    active = {k: r for k, r in active.items() if k[1] <= limits[k[0]]}
    expected = {key(r): r for r in candidate}
    assert len(expected) == len(candidate)
    updates = [
        {"id": str(active[k]["id"]), **r}
        for k, r in expected.items()
        if k in active and not same(active[k], r)
    ]
    inserts = [
        {"id": str(uuid4()), **r} for k, r in expected.items() if k not in active
    ]
    deletes = [str(r["id"]) for k, r in active.items() if k not in expected]
    return {
        "updates": updates,
        "inserts": inserts,
        "deletes": deletes,
        "unchanged": len(expected) - len(updates) - len(inserts),
        "limits": {tf: ts.isoformat() for tf, ts in limits.items()},
    }


def prepare(engine):
    folder = ROOT / f"phase1_reconcile_{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    folder.mkdir(parents=True)
    candidate, cutoff, extension = source_rows(folder)
    with engine.connect() as conn, conn.begin():
        conn.exec_driver_sql(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
        )
        sid = conn.execute(
            text("SELECT id FROM symbols WHERE canonical_name='XAUUSD'")
        ).scalar_one()
        before = snapshot(conn, sid)
        before_sig = signature(conn, "market_candles", sid)
        hist = protected(conn)
    plan = diff(before, candidate, cutoff)
    hashes = {
        "backup.json": save(folder, "backup.json", before),
        "candidate.json": save(folder, "candidate.json", candidate),
        "plan.json": save(folder, "plan.json", plan),
    }
    meta = {
        "symbol_id": str(sid),
        "signature": before_sig,
        "protected": hist,
        "sha256": hashes,
        "cutoff": cutoff.isoformat(),
        "source": extension,
        "offset_assumption": "UTC+2 December only, not independent DST certification",
    }
    save(folder, "manifest.json", meta)
    print(
        folder,
        json.dumps(
            {
                "source": extension,
                "backup": before_sig,
                "candidate": len(candidate),
                **{k: len(plan[k]) for k in ("updates", "inserts", "deletes")},
                "unchanged": plan["unchanged"],
                "limits": plan["limits"],
            }
        ),
        flush=True,
    )


def apply(engine, folder):
    meta = json.loads((folder / "manifest.json").read_text())
    for name, sha in meta["sha256"].items():
        assert digest(folder / name) == sha, name
    before = json.loads((folder / "backup.json").read_text())
    candidate = json.loads((folder / "candidate.json").read_text())
    plan = json.loads((folder / "plan.json").read_text())
    sid = meta["symbol_id"]
    with engine.connect() as conn, conn.begin():
        conn.exec_driver_sql("SET LOCAL lock_timeout='5s'")
        conn.exec_driver_sql("LOCK TABLE market_candles IN SHARE ROW EXCLUSIVE MODE")
        assert signature(conn, "market_candles", sid) == meta["signature"], (
            "Snapshot changed; prepare again"
        )
        hist_before = protected(conn)
        # No downstream trigger or incoming reference is allowed.
        assert not conn.execute(
            text(
                "SELECT 1 FROM pg_constraint "
                "WHERE confrelid='public.market_candles'::regclass AND contype='f'"
            )
        ).first()
        assert not conn.execute(
            text(
                "SELECT 1 FROM pg_trigger "
                "WHERE tgrelid='public.market_candles'::regclass AND NOT tgisinternal"
            )
        ).first()
        for id_ in plan["deletes"]:
            assert (
                conn.execute(
                    text("DELETE FROM market_candles WHERE id=:id AND symbol_id=:sid"),
                    {"id": id_, "sid": sid},
                ).rowcount
                == 1
            )
        for r in plan["updates"]:
            assert (
                conn.execute(
                    text(
                        "UPDATE market_candles SET open=:open, high=:high, "
                        "low=:low, close=:close, tick_volume=:tick_volume, "
                        "spread=:spread, is_complete=:is_complete "
                        "WHERE id=:id AND symbol_id=:sid"
                    ),
                    {**r, "sid": sid},
                ).rowcount
                == 1
            )
        for r in plan["inserts"]:
            assert (
                conn.execute(
                    text(
                        "INSERT INTO market_candles (id,symbol_id,timeframe,"
                        "open_time,open,high,low,close,tick_volume,spread,is_complete) "
                        "VALUES (:id,:sid,:timeframe,:open_time,:open,:high,:low,"
                        ":close,:tick_volume,:spread,:is_complete)"
                    ),
                    {**r, "sid": sid},
                ).rowcount
                == 1
            )
        after = snapshot(conn, sid)
        left = {key(r): r for r in after}
        assert len(left) == len(after)
        assert all(key(r) in left and same(left[key(r)], r) for r in candidate)
        check = diff(after, candidate, datetime.fromisoformat(meta["cutoff"]))
        assert not any(check[k] for k in ("updates", "inserts", "deletes"))
        limits = {tf: datetime.fromisoformat(v) for tf, v in plan["limits"].items()}

        def untouched(r):
            return (
                key(r)[0] not in limits or not START <= key(r)[1] <= limits[key(r)[0]]
            )

        assert {str(r["id"]): r for r in before if untouched(r)} == {
            str(r["id"]): json.loads(json.dumps(r, default=str))
            for r in after
            if untouched(r)
        }
        hist_after = protected(conn)
        assert hist_before == hist_after, "Protected tables changed; rollback"
        report = {
            "before": meta["signature"],
            "after": signature(conn, "market_candles", sid),
            "protected_before": hist_before,
            "protected_after": hist_after,
            "candidate_verified": len(candidate),
            "untouched_verified": True,
        }
    save(folder, "applied.json", report)
    print("COMMITTED", json.dumps(report), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "apply"))
    parser.add_argument("folder", nargs="?", type=Path)
    args = parser.parse_args()
    engine = create_engine(get_settings().require_database_url(), pool_pre_ping=True)
    try:
        if args.action == "prepare":
            prepare(engine)
        elif args.folder:
            apply(engine, args.folder)
        else:
            parser.error("apply requires the reviewed preparation folder")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
