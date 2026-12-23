"""Versioned, offline phase-2 replay. Never connects to a database or broker."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.market_data.qualified_history import END, START, qualified_grid  # noqa: E402
from app.performance.outcome_engine import (  # noqa: E402
    VERSION,
    OutcomeCandle,
    OutcomeSignal,
    SimulationCosts,
    evaluate_simulated_signal,
)
from ops.phase1_qualification import load_frames  # noqa: E402

CUTOFF = datetime.fromisoformat("2026-12-22T17:15:00+00:00")
PHASE1 = ROOT / "data/replay/phase1_close_20261222T1730Z"
DEFAULT_FOLDER = ROOT / "data/replay/phase2_causal_v2_20261222"


def read_lines(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line
    ]


def dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def dec(value: object) -> Decimal:
    return Decimal(str(value))


def load_candles() -> list[OutcomeCandle]:
    m15 = load_frames()["M15"]
    candles = [
        OutcomeCandle(
            t.to_pydatetime(),
            dec(row.high),
            dec(row.low),
            dec(row.open),
            dec(row.close),
        )
        for t, row in m15.iterrows()
    ]
    tail = [r for r in read_lines(PHASE1 / "tail.jsonl") if r["timeframe"] == "M15"]
    candles.extend(
        [
            OutcomeCandle(
                dt(r["open_time"]),
                dec(r["high"]),
                dec(r["low"]),
                dec(r["open"]),
                dec(r["close"]),
            )
            for r in tail
        ]
    )
    assert len(candles) == len({c.timestamp for c in candles}) == 7072
    assert candles[-1].timestamp == dt("2026-12-22T17:00:00+00:00")
    return candles


def replay(folder: Path) -> dict:
    signals = read_lines(folder / "signals.jsonl")
    trades = read_lines(folder / "trades.jsonl")
    exits = read_lines(folder / "exits.jsonl")
    assert len(signals) == len(trades) == 108 and len(exits) == 100
    baseline = {r["signal_id"]: r for r in trades}
    assert set(baseline) == {s["id"] for s in signals}
    fictive = {r["performance_trade_id"] for r in exits if r["target"] == "TP3"}
    candles = load_candles()
    qualified = frozenset(qualified_grid("M15").to_pydatetime())
    # The extra daily closure just after the bounded grid is corroborated
    # by the phase-1 recorded tail; no extrapolation past the snapshot.
    closure_end = dt("2026-12-21T23:00:00+00:00")

    def expected(t: datetime) -> bool:
        if START <= t < END:
            return t in qualified
        return not END <= t < closure_end

    results = []
    for s in sorted(signals, key=lambda r: (r["generated_at"], r["id"])):
        old = baseline[s["id"]]
        meta = s["performance_metadata"] or {}
        direction: Literal["BUY", "SELL"] = "BUY" if s["direction"] == "BUY" else "SELL"
        assert s["direction"] in {"BUY", "SELL"}
        entry = dec(s["entry_max"] if direction == "BUY" else s["entry_min"])
        tp1, tp2, tp3 = [
            dec(s[k]) if s[k] is not None else None
            for k in ("take_profit_1", "take_profit_2", "take_profit_3")
        ]
        assert tp3 is None
        # Strict historical reading: no versioned entry/fee/management contract.
        # Separate scenario repairs the unspecified historic allocation/BE.
        if tp1 is None and tp2 is None:
            tp1 = dec(s["take_profit"])
            allocations = (Decimal("1"), Decimal("0"), Decimal("0"))
            be = "NONE"
        else:
            assert tp1 is not None and tp2 is not None
            allocations = (Decimal("0.40"), Decimal("0.60"), Decimal("0"))
            be = meta.get("breakeven_mode") or "TP1"
        levels = OutcomeSignal(
            direction,
            entry,
            dec(s["stop_loss"]),
            tp1,
            tp2,
            tp3,
            dt(s["generated_at"]),
            dt(s["expires_at"]),
        )
        risk = abs(entry - levels.stop_loss)
        costs = SimulationCosts(
            spread=Decimal("0.15"),
            slippage=Decimal("0.20"),
            commission_r=Decimal("7") / Decimal("100") / risk,
        )
        try:
            result = evaluate_simulated_signal(
                levels,
                candles,
                allocations=allocations,
                breakeven_mode=be,
                as_of=CUTOFF,
                expected_open=expected,
                costs=costs,
            )
            assert all(e.target != "TP3" for e in result.exits)
            allocation = sum((e.allocation for e in result.exits), Decimal("0"))
            if result.status == "CLOSED":
                assert allocation == Decimal("1")
                assert result.realized_r == sum(
                    (e.realized_r for e in result.exits), Decimal("0")
                )
            assert allocation <= Decimal("1")
            assert all(e.realized_r == e.gross_r - e.cost_r for e in result.exits)
            if result.status in {"AMBIGUOUS", "DATA_UNAVAILABLE", "PENDING"}:
                assert result.realized_r is None
            scenario = asdict(result)
            scenario["estimated_pnl_usd"] = (
                sum(
                    (
                        (e.realized_r * Decimal("500")).quantize(
                            Decimal("0.0000000001")
                        )
                        for e in result.exits
                    ),
                    Decimal("0"),
                )
                if result.realized_r is not None
                else None
            )
        except ValueError as exc:
            scenario = {
                "status": "DATA_UNAVAILABLE",
                "outcome": "DATA_UNAVAILABLE",
                "realized_r": None,
                "reason": str(exc),
                "exits": [],
            }
        results.append(
            {
                "signal_id": s["id"],
                "generated_at": s["generated_at"],
                "baseline": old,
                "baseline_fictive_tp3": old["id"] in fictive,
                "strict": {
                    "status": "DATA_UNAVAILABLE",
                    "realized_r": None,
                    "reason": "original versioned management/cost/entry "
                    "contract unavailable",
                },
                "scenario_plan": {
                    "levels": asdict(levels),
                    "allocations": allocations,
                    "breakeven_mode": be,
                    "costs": asdict(costs),
                },
                "scenario": scenario,
            }
        )
    assert len(fictive) == 14
    counts = Counter(r["scenario"]["status"] for r in results)
    transitions = Counter(
        f"{r['baseline']['status']} -> {r['scenario']['status']}" for r in results
    )
    closed_old = [r for r in results if r["baseline"]["status"] == "CLOSED"]
    closed_new = [r for r in results if r["scenario"]["status"] == "CLOSED"]
    common = [r for r in closed_new if r["baseline"]["status"] == "CLOSED"]

    def sum_r(rows: list[dict], key: str) -> Decimal:
        return sum((dec(r[key]["realized_r"]) for r in rows), Decimal("0"))

    return {
        "version": VERSION,
        "cutoff": CUTOFF,
        "symbol": "XAUUSD",
        "input_sha256": {
            name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in ("signals.jsonl", "trades.jsonl", "exits.jsonl")
        },
        "engine_sha256": hashlib.sha256(
            (ROOT / "app/performance/outcome_engine.py").read_bytes()
        ).hexdigest(),
        "phase1_tail_sha256": hashlib.sha256(
            (PHASE1 / "tail.jsonl").read_bytes()
        ).hexdigest(),
        "source_sha256": json.loads(
            (
                ROOT
                / "data/replay/phase1_reconcile_20261221T211001282496Z"
                / "artifact_sha256.json"
            ).read_text()
        ),
        "candle_count": len(candles),
        "signal_count": len(results),
        "strict_unavailable": len(results),
        "scenario_assumptions": {
            "entry": "exact price touch; BUY ask / SELL bid; "
            "no limit or stop order inferred",
            "targets": "legacy single final target 100%; two targets 40%/60%; no TP3",
            "breakeven": "persisted if present; else TP1 for two targets; "
            "NONE single target",
            "spread_price": "0.15",
            "slippage_price_per_fill": "0.20",
            "round_trip_commission_usd_per_100_oz": "7",
            "swap": "unknown, excluded",
            "risk_usd": "500 notionally",
            "observation": "closed M15 OHLC; ambiguous paths excluded",
        },
        "baseline_status": dict(Counter(r["baseline"]["status"] for r in results)),
        "baseline_outcome": dict(Counter(r["baseline"]["outcome"] for r in results)),
        "scenario_status": dict(counts),
        "scenario_outcome": dict(Counter(r["scenario"]["outcome"] for r in results)),
        "baseline_closed_r": sum_r(closed_old, "baseline"),
        "scenario_closed_r": sum_r(closed_new, "scenario"),
        "common_closed_count": len(common),
        "common_closed_baseline_r": sum_r(common, "baseline"),
        "common_closed_scenario_r": sum_r(common, "scenario"),
        "transitions": dict(transitions),
        "fictive_tp3_count": len(fictive),
        "scenario_fictive_tp3_count": 0,
        "fictive_tp3_cases": [
            r["signal_id"] for r in results if r["baseline_fictive_tp3"]
        ],
        "rows": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=DEFAULT_FOLDER)
    args = parser.parse_args()
    report = replay(args.folder)
    encoded = json.dumps(report, default=str, sort_keys=True, indent=2)
    assert encoded == json.dumps(
        replay(args.folder), default=str, sort_keys=True, indent=2
    )
    path = args.folder / "report.json"
    path.write_text(encoded + "\n", encoding="utf-8")
    print(
        json.dumps(
            {k: v for k, v in report.items() if k != "rows"}, default=str, indent=2
        )
    )


if __name__ == "__main__":
    main()
