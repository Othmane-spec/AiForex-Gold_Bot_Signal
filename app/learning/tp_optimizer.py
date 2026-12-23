"""Empirical Take Profit optimizer and post-TP1 retracement analysis."""

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import PerformanceTrade, Signal, TradeExit
from app.learning.types import TpAnalyticsSummary


class TakeProfitOptimizer:
    """Investigates target achievements, excursions, and post-TP1 reversals."""

    def analyze(self, session: Session) -> TpAnalyticsSummary:
        """Run deep empirical autopsy on all completed closed trades."""
        rows = session.execute(
            select(PerformanceTrade, Signal)
            .join(Signal, PerformanceTrade.signal_id == Signal.id)
            .where(
                PerformanceTrade.outcome.in_(
                    ["WIN", "LOSS", "PARTIAL_WIN", "BREAK_EVEN"]
                ),
                Signal.status != "REJECTED",
            )
        ).all()

        total_trades = len(rows)
        if total_trades == 0:
            return TpAnalyticsSummary(
                total_trades=0,
                tp1_hit_rate=Decimal("0"),
                tp2_hit_rate=Decimal("0"),
                tp3_hit_rate=Decimal("0"),
                sl_hit_rate=Decimal("0"),
                reversal_rate_after_tp1=Decimal("0"),
                average_mfe_r=Decimal("0"),
                average_mae_r=Decimal("0"),
                mfe_distribution={
                    "<1.0R": 0,
                    "1.0-1.5R": 0,
                    "1.5-2.0R": 0,
                    ">=2.0R": 0,
                },
                by_strategy=[],
                by_session=[],
                reversal_insights=["Données historiques insuffisantes pour l'analyse."],
            )

        tp1_count = 0
        tp2_count = 0
        tp3_count = 0
        sl_count = 0
        reversal_after_tp1_count = 0

        mfe_r_list: list[float] = []
        mae_r_list: list[float] = []
        mfe_buckets = {"<1.0R": 0, "1.0-1.5R": 0, "1.5-2.0R": 0, ">=2.0R": 0}

        strategy_stats: dict[str, dict[str, Any]] = {}
        session_stats: dict[str, dict[str, Any]] = {}

        for pt, sig in rows:
            strat = sig.strategy_name or "MULTI_STRATEGY"
            sess = sig.trading_session or "UNKNOWN"

            meta = pt.performance_metadata or {}
            mfe_r = float(meta.get("mfe_r", 0.0))
            mae_r = float(meta.get("mae_r", 1.0))
            mfe_r_list.append(mfe_r)
            mae_r_list.append(mae_r)

            if mfe_r < 1.0:
                mfe_buckets["<1.0R"] += 1
            elif mfe_r < 1.5:
                mfe_buckets["1.0-1.5R"] += 1
            elif mfe_r < 2.0:
                mfe_buckets["1.5-2.0R"] += 1
            else:
                mfe_buckets[">=2.0R"] += 1

            exits = session.scalars(
                select(TradeExit).where(TradeExit.performance_trade_id == pt.id)
            ).all()
            target_names = {e.target for e in exits}

            hit_tp1 = "TP1" in target_names
            hit_tp2 = "TP2" in target_names
            hit_tp3 = "TP3" in target_names
            hit_sl = "SL" in target_names

            if hit_tp1:
                tp1_count += 1
                # If hit TP1 but did not hit TP2, and ended in BE or SL -> reversal
                if not hit_tp2 and (
                    "BE" in target_names
                    or "SL" in target_names
                    or pt.outcome in ("PARTIAL_WIN", "BREAK_EVEN")
                ):
                    reversal_after_tp1_count += 1
            if hit_tp2:
                tp2_count += 1
            if hit_tp3:
                tp3_count += 1
            if hit_sl:
                sl_count += 1

            # Group by strategy
            st = strategy_stats.setdefault(
                strat, {"total": 0, "tp1": 0, "tp2": 0, "sl": 0, "wins": 0, "r": 0.0}
            )
            st["total"] += 1
            if hit_tp1:
                st["tp1"] += 1
            if hit_tp2:
                st["tp2"] += 1
            if hit_sl:
                st["sl"] += 1
            if pt.outcome in ("WIN", "PARTIAL_WIN"):
                st["wins"] += 1
            st["r"] += float(pt.realized_r or 0.0)

            # Group by session
            se = session_stats.setdefault(
                sess, {"total": 0, "tp1": 0, "tp2": 0, "sl": 0, "wins": 0, "r": 0.0}
            )
            se["total"] += 1
            if hit_tp1:
                se["tp1"] += 1
            if hit_tp2:
                se["tp2"] += 1
            if hit_sl:
                se["sl"] += 1
            if pt.outcome in ("WIN", "PARTIAL_WIN"):
                se["wins"] += 1
            se["r"] += float(pt.realized_r or 0.0)

        tot_dec = Decimal(str(total_trades))
        tp1_rate = (Decimal(str(tp1_count)) / tot_dec * Decimal("100")).quantize(
            Decimal("0.1")
        )
        tp2_rate = (Decimal(str(tp2_count)) / tot_dec * Decimal("100")).quantize(
            Decimal("0.1")
        )
        tp3_rate = (Decimal(str(tp3_count)) / tot_dec * Decimal("100")).quantize(
            Decimal("0.1")
        )
        sl_rate = (Decimal(str(sl_count)) / tot_dec * Decimal("100")).quantize(
            Decimal("0.1")
        )

        reversal_rate = (
            (
                Decimal(str(reversal_after_tp1_count))
                / Decimal(str(tp1_count))
                * Decimal("100")
            ).quantize(Decimal("0.1"))
            if tp1_count > 0
            else Decimal("0")
        )

        avg_mfe = (
            Decimal(str(round(sum(mfe_r_list) / len(mfe_r_list), 2)))
            if mfe_r_list
            else Decimal("0")
        )
        avg_mae = (
            Decimal(str(round(sum(mae_r_list) / len(mae_r_list), 2)))
            if mae_r_list
            else Decimal("0")
        )

        # Format by_strategy breakdown
        by_strategy_list = []
        for strat_name, s in strategy_stats.items():
            tot = s["total"]
            by_strategy_list.append(
                {
                    "strategy_name": strat_name,
                    "total_trades": tot,
                    "tp1_hit_rate": round(s["tp1"] / tot * 100, 1) if tot else 0,
                    "tp2_hit_rate": round(s["tp2"] / tot * 100, 1) if tot else 0,
                    "sl_hit_rate": round(s["sl"] / tot * 100, 1) if tot else 0,
                    "win_rate": round(s["wins"] / tot * 100, 1) if tot else 0,
                    "net_r": round(s["r"], 2),
                }
            )

        # Format by_session breakdown
        by_session_list = []
        for sess_name, s in session_stats.items():
            tot = s["total"]
            by_session_list.append(
                {
                    "session_name": sess_name,
                    "total_trades": tot,
                    "tp1_hit_rate": round(s["tp1"] / tot * 100, 1) if tot else 0,
                    "tp2_hit_rate": round(s["tp2"] / tot * 100, 1) if tot else 0,
                    "sl_hit_rate": round(s["sl"] / tot * 100, 1) if tot else 0,
                    "win_rate": round(s["wins"] / tot * 100, 1) if tot else 0,
                    "net_r": round(s["r"], 2),
                }
            )

        sorted_mfe = sorted(mfe_r_list)
        mid = len(sorted_mfe) // 2
        median_mfe = (
            (sorted_mfe[mid - 1] + sorted_mfe[mid]) / 2
            if len(sorted_mfe) % 2 == 0
            else sorted_mfe[mid]
        )
        sample_note = (
            f"Échantillon limité (n={total_trades} < 30) : interpréter avec prudence."
            if total_trades < 30
            else f"Échantillon analysé : n={total_trades} trades clôturés."
        )
        insights = [
            (
                f"TP1 atteint sur {tp1_rate}% des trades, TP2 sur {tp2_rate}%, "
                f"TP3 sur {tp3_rate}%, SL sur {sl_rate}%."
            ),
            (
                f"Retournement après TP1 (sans atteindre TP2) : {reversal_rate}% "
                "des trades ayant touché TP1."
            ),
            (
                f"Excursion favorable (MFE) moyenne {avg_mfe}R "
                f"(médiane {median_mfe:.2f}R) | MAE moyenne {avg_mae}R."
            ),
            sample_note,
        ]

        return TpAnalyticsSummary(
            total_trades=total_trades,
            tp1_hit_rate=tp1_rate,
            tp2_hit_rate=tp2_rate,
            tp3_hit_rate=tp3_rate,
            sl_hit_rate=sl_rate,
            reversal_rate_after_tp1=reversal_rate,
            average_mfe_r=avg_mfe,
            average_mae_r=avg_mae,
            mfe_distribution=mfe_buckets,
            by_strategy=by_strategy_list,
            by_session=by_session_list,
            reversal_insights=insights,
        )
