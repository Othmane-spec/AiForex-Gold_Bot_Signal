"""Read-only source qualification and isolated replay; never connects to production."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.indicators import ema
from app.database.models.base import Base
from app.database.models.entities import MarketCandle
from app.database.session import get_database_engine
from app.market_data.candle_collector import CandleCollector
from app.market_data.data_validator import DataValidator
from app.market_data.decision_quality import validate_decision_frames
from app.market_data.errors import MarketDataError
from app.market_data.repository import MarketDataRepository
from app.market_data.runner import MarketDataProcess

SOURCE = Path("data/replay/phase1_reconcile_20261221T211001282496Z")
START = pd.Timestamp("2026-09-01T09:00:00Z")
END = pd.Timestamp("2026-12-21T21:00:00Z")
SWITCH = pd.Timestamp("2026-10-25T00:00:00Z")
TICK = 0.01  # measured contract tick size; no performance tuning
HOLIDAY_CLOSES = {
    "2026-09-07": "2026-09-07T18:30:00Z",
    "2026-11-26": "2026-11-26T19:30:00Z",
    "2026-11-27": "2026-11-27T19:45:00Z",
}


def expected_quarters():
    """Observed demo session model, not a broker guarantee."""
    all_times = pd.date_range(START, END - timedelta(minutes=15), freq="15min")
    et = all_times.tz_convert("America/New_York")
    close_hour = pd.Series(16, index=all_times)
    close_hour.loc[(all_times >= "2026-10-25") & (all_times < "2026-11-01")] = 17
    regular = (
        ((et.dayofweek <= 3) & ((et.hour < close_hour) | (et.hour >= 18)))
        | ((et.dayofweek == 4) & (et.hour < close_hour))
        | ((et.dayofweek == 6) & (et.hour >= 18))
    )
    result = all_times[regular]
    for day, close in HOLIDAY_CLOSES.items():
        cutoff = pd.Timestamp(close)
        regular_close = pd.Timestamp(
            f"{day}T16:00:00", tz="America/New_York"
        ).tz_convert("UTC")
        result = result[~((result >= cutoff) & (result < regular_close))]
    return result


def load_frames():
    hashes = json.loads((SOURCE / "artifact_sha256.json").read_text())
    frames = {}
    for tf in ("H1", "M15"):
        file = SOURCE / f"raw_{tf}.json"
        assert hashlib.sha256(file.read_bytes()).hexdigest() == hashes[file.name]
        frame = pd.DataFrame(json.loads(file.read_text()))
        raw = pd.to_datetime(frame.raw_epoch, unit="s", utc=True)
        offsets = (raw < SWITCH).astype(int) + 2
        frame["offset_hours"] = offsets
        frame.index = pd.DatetimeIndex(raw - pd.to_timedelta(offsets, unit="h"))
        frame.index.name = "open_time"
        frame = frame.loc[(frame.index >= START) & (frame.index < END)].copy()
        assert frame.index.is_unique and frame.index.is_monotonic_increasing
        frame["is_complete"] = True
        candles = CandleCollector.normalize(
            [{**r, "time": int(ts.timestamp())} for ts, r in frame.iterrows()],
            "XAUUSD",
            tf,
            now=END.to_pydatetime(),
        )
        DataValidator().validate_candles(candles, now=END.to_pydatetime())
        frames[tf] = frame
    return frames


def alignment(frames):
    expected = expected_quarters()
    actual = frames["M15"].index
    missing, extra = expected.difference(actual), actual.difference(expected)
    h1, m15 = frames["H1"], frames["M15"]
    group = m15.groupby(m15.index.floor("h"))
    agg = group.agg(
        n=("close", "size"),
        o=("open", "first"),
        h=("high", "max"),
        l=("low", "min"),
        c=("close", "last"),
        v=("tick_volume", "sum"),
    )
    joined = h1.join(agg, how="outer")
    bad = joined[
        (joined.open != joined.o)
        | (joined.high != joined.h)
        | (joined.low != joined.l)
        | (joined.close != joined.c)
        | (joined.tick_volume != joined.v)
    ]
    return {
        "missing_quarters": [str(x) for x in missing],
        "extra_quarters": [str(x) for x in extra],
        "cross_hours": len(joined),
        "cross_errors": [str(x) for x in bad.index],
        "partial_holiday_hours": [str(x) for x in joined[joined.n != 4].index],
    }


def convergence(frames):
    result = {}
    # Compare causal rolling EMA200 with each available prefix, never future bars.
    for tf, f in frames.items():
        close = f.close
        reference = ema(close, 200)
        observations = []
        for depth in (250, 500, 750, 1000, 1250, 1500):
            deltas = []
            # Last 200 observations, each independently initialized.
            for end in range(len(close) - 199, len(close) + 1):
                if end >= depth + 50:
                    e = ema(close.iloc[end - depth : end], 200).iloc[-1]
                    deltas.append(abs(float(e - reference.iloc[end - 1])))
            observations.append(
                {
                    "depth": depth,
                    "n": len(deltas),
                    "max_error": max(deltas) if deltas else None,
                    "final_ema": float(ema(close.tail(depth), 200).iloc[-1]),
                    "within_tick": bool(deltas) and max(deltas) <= TICK,
                }
            )
        result[tf] = observations
    return result


class ReplayGateway:
    def __init__(self, frames):
        self.frames = frames

    def get_rates(self, symbol, timeframe, start, end):
        frame = self.frames[timeframe]
        window = frame.loc[(frame.index >= start) & (frame.index <= end)]
        return [{**r, "time": int(ts.timestamp())} for ts, r in window.iterrows()]


def replay(frames):
    """Real collector/repository + a real local SQLite connection failure.

    No AI, notification or order worker is configured. No production URL is used.
    """
    with TemporaryDirectory(prefix="phase1-replay-") as temp:
        path = Path(temp) / "market.db"
        url = f"sqlite:///{path.as_posix()}"
        engine = get_database_engine(url)
        Base.metadata.create_all(engine)
        gateway = ReplayGateway(frames)
        process = MarketDataProcess(gateway, {"XAUUSD": "XAUUSD"}, url)
        cycles = []
        for at in (
            "2026-12-21T17:00:05Z",
            "2026-12-21T17:15:05Z",
            "2026-12-21T18:00:05Z",
        ):
            now = pd.Timestamp(at).to_pydatetime()
            started = monotonic()
            h = process.collect_timeframe("H1", now=now)
            m = process.collect_timeframe("M15", now=now)
            with Session(engine) as session:
                repo = MarketDataRepository(session)
                symbol = repo.get_symbol("XAUUSD")
                assert symbol is not None
                h1 = repo.get_candles_dataframe(symbol.id, "H1", limit=250)
                m15 = repo.get_candles_dataframe(symbol.id, "M15", limit=250)
                validate_decision_frames("XAUUSD", h1, m15, now)
                before = len(session.scalars(select(MarketCandle)).all())
            cycles.append(
                {
                    "time": at,
                    "H1": h,
                    "M15": m,
                    "seconds": monotonic() - started,
                    "total": before,
                }
            )
        # Force the next real checkout to fail on a nonexistent parent directory.
        # A new URL isolates the fault entirely from production and healthy replay.
        invalid_url = f"sqlite:///{(Path(temp) / 'missing' / 'market.db').as_posix()}"
        bad = MarketDataProcess(gateway, {"XAUUSD": "XAUUSD"}, invalid_url)
        failed = False
        try:
            bad.collect_timeframe("M15", now=now)
        except MarketDataError:
            failed = True
        # Recover using the very same failed URL after restoring its directory.
        invalid_engine = get_database_engine(invalid_url)
        (Path(temp) / "missing").mkdir()
        Base.metadata.create_all(invalid_engine)
        recovered = bad.collect_timeframe("M15", now=now)
        with Session(engine) as session:
            after_fault = len(session.scalars(select(MarketCandle)).all())
        restarted = MarketDataProcess(gateway, {"XAUUSD": "XAUUSD"}, url)
        restarted.collect_timeframe("H1", now=now)
        restarted.collect_timeframe("M15", now=now)
        with Session(engine) as session:
            final = len(session.scalars(select(MarketCandle)).all())
        engine.dispose()
        invalid_engine.dispose()
        assert failed and recovered > 0 and before == after_fault == final
        return {
            "cycles": cycles,
            "real_local_connection_failure": failed,
            "recovered_rows": recovered,
            "idempotence": final == before,
        }


def main():
    frames = load_frames()
    check = alignment(frames)
    assert not any(
        check[k] for k in ("missing_quarters", "extra_quarters", "cross_errors")
    ), check
    output = (
        SOURCE.parent / f"phase1_qualification_{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    )
    output.mkdir()
    files = {}
    for tf, frame in frames.items():
        path = output / f"normalized_{tf}.csv"
        frame.to_csv(path)
        files[tf] = {
            "rows": len(frame),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    report = {
        "scope": "historical replay candidate, empirical UTC model",
        "files": files,
        "alignment": check,
        "ema200": convergence(frames),
        "replay": replay(frames),
    }
    (output / "report.json").write_text(json.dumps(report, indent=2))
    print(output, json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
