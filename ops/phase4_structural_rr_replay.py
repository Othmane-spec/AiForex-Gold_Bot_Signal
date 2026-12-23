"""Offline diagnostic of the structural RR rule on preserved historical signals."""

import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pandas as pd

from app.risk.plan import plan_risk, round_price
from app.risk.take_profit_engine import AdvancedTakeProfitEngine
from ops.phase1_qualification import load_frames


def main() -> None:
    D = Decimal
    source = Path("data/replay/phase2_causal_v2_20261222/signals.jsonl")
    output = Path("data/replay/phase4_risk_v4_20261222/structural_rr_review.json")
    frames = load_frames()
    rows = []
    engine = AdvancedTakeProfitEngine()
    for line in source.read_text(encoding="utf-8").splitlines():
        signal = json.loads(line)
        direction = signal["direction"]
        time = pd.Timestamp(signal["generated_at"])
        h1 = frames["H1"]
        m15 = frames["M15"]
        h1 = h1.loc[h1.index + pd.Timedelta(hours=1) <= time].tail(325)
        m15 = m15.loc[m15.index + pd.Timedelta(minutes=15) <= time].tail(283)
        row = {
            "id": signal["id"],
            "direction": direction,
            "generated_at": time.isoformat(),
        }
        if (
            len(h1) < 325
            or len(m15) < 283
            or h1.index[-1] != time.floor("h") - pd.Timedelta(hours=1)
            or m15.index[-1] != time.floor("15min") - pd.Timedelta(minutes=15)
        ):
            row["status"] = "NO_QUALIFIED_FRAME"
            rows.append(row)
            continue
        entry = round_price(
            D(signal["entry_max" if direction == "BUY" else "entry_min"]),
            D("0.01"),
            up=direction == "BUY",
        )
        stop = round_price(D(signal["stop_loss"]), D("0.01"), up=direction == "SELL")
        plan = engine.calculate_structural(
            direction=direction,
            entry=entry,
            stop_loss=stop,
            tick_size=D("0.01"),
            h1=h1,
            m15=m15,
            as_of=time.to_pydatetime(),
            spread=D("0.15"),
        )
        if plan is None:
            row["status"] = "NO_USABLE_STRUCTURE"
        else:
            metrics = plan_risk(
                direction=direction,
                entry=entry,
                stop=stop,
                targets=(plan.take_profit_1, plan.take_profit_2, None),
                allocations=plan.partial_tp_allocations,
                breakeven_mode=plan.breakeven_mode,
                slippage=D("0.20"),
                commission_r=D("7") / (abs(entry - stop) * 100),
            )
            row.update(
                status="RR_PASS" if metrics.net_weighted_rr >= D("2") else "RR_REJECT",
                entry=str(entry),
                stop=str(stop),
                tp1=str(plan.take_profit_1),
                tp2=str(plan.take_profit_2),
                net_weighted_rr=str(metrics.net_weighted_rr),
                structural_evidence=plan.trade_management_notes[-1],
            )
        rows.append(row)
    report = {
        "analysis_only": True,
        "production_writes": False,
        "order_execution": False,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "source": str(source),
        "assumptions": {
            "spread": "0.15",
            "slippage_per_fill": "0.20",
            "round_trip_commission_per_lot_usd": "7",
            "contract_size": 100,
            "tick_size": "0.01",
            "H1_bars": 325,
            "M15_bars": 283,
            "minimum_net_rr": "2",
            "swap_unavailable": True,
        },
        "counts": dict(Counter(row["status"] for row in rows)),
        "total": len(rows),
        "rows": rows,
    }
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report["counts"], "total", report["total"])


if __name__ == "__main__":
    main()
