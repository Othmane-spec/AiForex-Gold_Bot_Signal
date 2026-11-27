"""Empirical Strategy Benchmark and Comparative Optimizer."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import PerformanceTrade, Signal, TradeExit
from app.learning.types import StrategyBenchmark


class StrategyOptimizer:
    """Evaluates and compares trading strategies on historical XAUUSD executions."""

    # Default structural alignments per quantitative design
    STRATEGY_DEFAULTS = {
        "EMA_PULLBACK": {
            "optimal_regime": "BULLISH_TREND / BEARISH_TREND",
            "default_weakness": (
                "Faux signaux en compression de volatilité et consolidation"
            ),
        },
        "BREAKOUT_RETEST": {
            "optimal_regime": "HIGH_VOLATILITY / BREAKOUT",
            "default_weakness": (
                "Sensibilité aux fausses cassures de range et sweeps institutionnels"
            ),
        },
        "LIQUIDITY_SWEEP_MSS": {
            "optimal_regime": "RANGING / REVERSAL",
            "default_weakness": (
                "Retracement prématuré si le momentum institutionnel persiste"
            ),
        },
        "MULTI_STRATEGY": {
            "optimal_regime": "ALL_REGIMES",
            "default_weakness": (
                "Manque de filtrage de régime de marché avant la mise à jour v2"
            ),
        },
    }

    def compare(self, session: Session) -> list[StrategyBenchmark]:
        """Generate benchmark matrix for all active and legacy strategies."""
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

        if not rows:
            return []

        # Group data by strategy
        by_strat: dict[str, list[tuple[PerformanceTrade, Signal]]] = {}
        for pt, sig in rows:
            strat = sig.strategy_name or "MULTI_STRATEGY"
            by_strat.setdefault(strat, []).append((pt, sig))

        benchmarks: list[StrategyBenchmark] = []

        # Represent the 3 core strategies + MULTI_STRATEGY in a logical order
        ordered_keys = [
            "EMA_PULLBACK",
            "BREAKOUT_RETEST",
            "LIQUIDITY_SWEEP_MSS",
            "MULTI_STRATEGY",
        ]
        for key in by_strat:
            if key not in ordered_keys:
                ordered_keys.append(key)

        for strat_name in ordered_keys:
            strat_rows = by_strat.get(strat_name, [])
            total = len(strat_rows)
            if total == 0:
                continue

            wins = 0
            losses = 0
            realized_r_total = Decimal("0")
            gross_profit_r = Decimal("0")
            gross_loss_r = Decimal("0")
            tp1_hits = 0
            tp2_hits = 0

            # Session breakdown
            session_r: dict[str, Decimal] = {}
            # Regime breakdown
            regime_r: dict[str, Decimal] = {}

            for pt, sig in strat_rows:
                r_val = pt.realized_r if pt.realized_r is not None else Decimal("0")
                realized_r_total += r_val

                if pt.outcome in ("WIN", "PARTIAL_WIN"):
                    wins += 1
                    if r_val > 0:
                        gross_profit_r += r_val
                elif pt.outcome == "LOSS":
                    losses += 1
                    if r_val < 0:
                        gross_loss_r += abs(r_val)
                elif pt.outcome == "BREAK_EVEN":
                    # Break-even can be counted neutrally or with its small realized_r
                    if r_val > 0:
                        gross_profit_r += r_val
                    elif r_val < 0:
                        gross_loss_r += abs(r_val)

                # Check exits
                exits = session.scalars(
                    select(TradeExit).where(TradeExit.performance_trade_id == pt.id)
                ).all()
                targets = {e.target for e in exits}
                if "TP1" in targets:
                    tp1_hits += 1
                if "TP2" in targets:
                    tp2_hits += 1

                # Track session
                sess = sig.trading_session or "UNKNOWN"
                session_r[sess] = session_r.get(sess, Decimal("0")) + r_val

                # Track regime
                meta = sig.performance_metadata or {}
                reg = meta.get("market_regime") or "UNKNOWN"
                regime_r[reg] = regime_r.get(reg, Decimal("0")) + r_val

            tot_dec = Decimal(str(total))
            win_rate = (Decimal(str(wins)) / tot_dec * Decimal("100")).quantize(
                Decimal("0.1")
            )
            avg_r = (realized_r_total / tot_dec).quantize(Decimal("0.01"))
            tp1_rate = (Decimal(str(tp1_hits)) / tot_dec * Decimal("100")).quantize(
                Decimal("0.1")
            )
            tp2_rate = (Decimal(str(tp2_hits)) / tot_dec * Decimal("100")).quantize(
                Decimal("0.1")
            )

            if gross_loss_r > 0:
                pf = (gross_profit_r / gross_loss_r).quantize(Decimal("0.01"))
            elif gross_profit_r > 0:
                pf = Decimal("99.99")
            else:
                pf = Decimal("0.00")

            # Determine best and worst sessions
            if session_r:
                sorted_sess = sorted(
                    session_r.items(), key=lambda x: x[1], reverse=True
                )
                best_sess = (
                    f"{sorted_sess[0][0]} (+{sorted_sess[0][1]:.2f}R)"
                    if sorted_sess[0][1] > 0
                    else sorted_sess[0][0]
                )
                worst_sess = f"{sorted_sess[-1][0]} ({sorted_sess[-1][1]:.2f}R)"
            else:
                best_sess = "N/A"
                worst_sess = "N/A"

            defaults = self.STRATEGY_DEFAULTS.get(
                strat_name,
                {
                    "optimal_regime": "VARIABLE",
                    "default_weakness": (
                        "Échantillon limité pour déterminer une faiblesse unique"
                    ),
                },
            )

            # Optimal regime: from data if available, otherwise structural default
            best_regime_candidate = defaults["optimal_regime"]
            if regime_r:
                sorted_reg = sorted(regime_r.items(), key=lambda x: x[1], reverse=True)
                if sorted_reg[0][1] > 0:
                    best_regime_candidate = (
                        f"{sorted_reg[0][0]} (+{sorted_reg[0][1]:.2f}R)"
                    )

            # Specific weakness insights
            weakness = defaults["default_weakness"]
            if tp1_hits > 0 and tp2_hits == 0:
                weakness = (
                    "Reflux systématique après TP1 (1.0R) - "
                    "aucun trade n'a converti TP2 (2.0R)"
                )

            benchmarks.append(
                StrategyBenchmark(
                    strategy_name=strat_name,
                    total_trades=total,
                    wins=wins,
                    losses=losses,
                    win_rate=win_rate,
                    realized_r=realized_r_total.quantize(Decimal("0.01")),
                    average_r=avg_r,
                    profit_factor=pf,
                    tp1_hit_rate=tp1_rate,
                    tp2_hit_rate=tp2_rate,
                    best_session=best_sess,
                    worst_session=worst_sess,
                    optimal_regime=best_regime_candidate,
                    recurrent_weakness=weakness,
                )
            )

        return benchmarks
