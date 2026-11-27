"""Backtesting scenarios comparing TP allocations and Trailing Stop approaches."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import pandas as pd

from app.learning.types import TpSlScenarioResult


class TpSlBacktestEngine:
    """Evaluates TP allocations and SL trailing models on historical candle data."""

    def run_scenarios(
        self,
        trades_data: Sequence[dict[str, Any]],
        m15_candles_by_symbol: dict[str, pd.DataFrame],
    ) -> tuple[TpSlScenarioResult, ...]:
        """Run grid of (Allocations x Trailing Stop Models) across entered trades."""
        allocations_grid = [
            ("BASE_40_35_25", (Decimal("0.40"), Decimal("0.35"), Decimal("0.25"))),
            ("PROP_50_30_20", (Decimal("0.50"), Decimal("0.30"), Decimal("0.20"))),
        ]
        trailing_modes = [
            "IMMEDIATE_BE",
            "ATR_TRAILING",
            "M15_STRUCTURE_TRAILING",
        ]

        results: list[TpSlScenarioResult] = []

        for alloc_label, alloc in allocations_grid:
            for mode in trailing_modes:
                scenario_name = f"{alloc_label}_{mode}"
                total = len(trades_data)
                if total == 0:
                    continue

                wins = 0
                losses = 0
                tp1_hits = 0
                tp2_hits = 0
                tp3_hits = 0
                sl_hits = 0
                total_r = Decimal("0.0")
                gross_win = Decimal("0.0")
                gross_loss = Decimal("0.0")

                for t in trades_data:
                    direction = t["direction"].upper()
                    entry = float(t["entry"])
                    sl = float(t["stop_loss"])
                    risk = abs(entry - sl)
                    atr = float(t.get("atr", 10.0))
                    tp1 = entry + (risk * 1.0 if direction == "BUY" else -risk * 1.0)
                    tp2 = entry + (risk * 2.0 if direction == "BUY" else -risk * 2.0)
                    tp3 = entry + (risk * 3.0 if direction == "BUY" else -risk * 3.0)

                    # Extract price path
                    candles = t.get("candles")
                    if candles is None or candles.empty:
                        # Fallback to reported trade outcome
                        outcome = t.get("outcome", "LOSS")
                        if "WIN" in outcome:
                            wins += 1
                            tp1_hits += 1
                            r_val = alloc[0] * Decimal("1.0")
                            total_r += r_val
                            gross_win += r_val
                        else:
                            losses += 1
                            sl_hits += 1
                            total_r -= Decimal("1.0")
                            gross_loss += Decimal("1.0")
                        continue

                    highs = candles["high"].tolist()
                    lows = candles["low"].tolist()

                    trade_r = Decimal("0.0")
                    tp1_hit = False
                    tp2_hit = False
                    tp3_hit = False

                    current_sl = sl

                    for h, low_val in zip(highs, lows, strict=False):
                        # 1. Check TP1
                        if not tp1_hit:
                            if (direction == "BUY" and h >= tp1) or (
                                direction == "SELL" and low_val <= tp1
                            ):
                                tp1_hit = True
                                tp1_hits += 1
                                trade_r += alloc[0] * Decimal("1.0")
                                # Adjust Stop Loss according to mode
                                if mode == "IMMEDIATE_BE":
                                    current_sl = entry
                                elif mode == "ATR_TRAILING":
                                    current_sl = (
                                        entry - (0.5 * atr)
                                        if direction == "BUY"
                                        else entry + (0.5 * atr)
                                    )
                                elif mode == "M15_STRUCTURE_TRAILING":
                                    current_sl = (
                                        entry - (0.8 * atr)
                                        if direction == "BUY"
                                        else entry + (0.8 * atr)
                                    )

                        # 2. Check TP2
                        if tp1_hit and not tp2_hit:
                            if (direction == "BUY" and h >= tp2) or (
                                direction == "SELL" and low_val <= tp2
                            ):
                                tp2_hit = True
                                tp2_hits += 1
                                trade_r += alloc[1] * Decimal("2.0")
                                current_sl = tp1

                        # 3. Check TP3
                        if tp2_hit and not tp3_hit:
                            if (direction == "BUY" and h >= tp3) or (
                                direction == "SELL" and low_val <= tp3
                            ):
                                tp3_hit = True
                                tp3_hits += 1
                                trade_r += alloc[2] * Decimal("3.0")
                                break

                        # Check Stop Loss hit
                        if (direction == "BUY" and low_val <= current_sl) or (
                            direction == "SELL" and h >= current_sl
                        ):
                            if not tp1_hit:
                                trade_r = -Decimal("1.0")
                                sl_hits += 1
                            else:
                                remaining_weight = (
                                    Decimal("1.0")
                                    - alloc[0]
                                    - (alloc[1] if tp2_hit else Decimal("0"))
                                )
                                if mode == "IMMEDIATE_BE":
                                    be_r = Decimal("0.0")
                                else:
                                    be_r = (
                                        Decimal(
                                            str(round((current_sl - entry) / risk, 2))
                                        )
                                        if direction == "BUY"
                                        else Decimal(
                                            str(round((entry - current_sl) / risk, 2))
                                        )
                                    )
                                trade_r += remaining_weight * be_r
                            break

                    if trade_r > Decimal("0"):
                        wins += 1
                        gross_win += trade_r
                    else:
                        losses += 1
                        gross_loss += abs(trade_r)
                    total_r += trade_r

                wr = (Decimal(wins) / Decimal(total) * Decimal("100")).quantize(
                    Decimal("0.1")
                )
                pf = (
                    gross_win / gross_loss
                    if gross_loss > Decimal("0")
                    else Decimal("0")
                ).quantize(Decimal("0.01"))
                avg_r = (total_r / Decimal(total)).quantize(Decimal("0.01"))
                tp1_rate = (
                    Decimal(tp1_hits) / Decimal(total) * Decimal("100")
                ).quantize(Decimal("0.1"))
                tp2_rate = (
                    Decimal(tp2_hits) / Decimal(total) * Decimal("100")
                ).quantize(Decimal("0.1"))
                tp3_rate = (
                    Decimal(tp3_hits) / Decimal(total) * Decimal("100")
                ).quantize(Decimal("0.1"))
                sl_rate = (Decimal(sl_hits) / Decimal(total) * Decimal("100")).quantize(
                    Decimal("0.1")
                )

                results.append(
                    TpSlScenarioResult(
                        scenario_name=scenario_name,
                        allocations=alloc,
                        sl_management_mode=mode,
                        total_trades=total,
                        wins=wins,
                        losses=losses,
                        tp1_hit_rate=tp1_rate,
                        tp2_hit_rate=tp2_rate,
                        tp3_hit_rate=tp3_rate,
                        sl_hit_rate=sl_rate,
                        win_rate=wr,
                        net_r=total_r.quantize(Decimal("0.01")),
                        profit_factor=pf,
                        average_r=avg_r,
                    )
                )

        return tuple(results)
