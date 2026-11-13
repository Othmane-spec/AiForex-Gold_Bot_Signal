"""Human-governed performance metrics segmented by session and strategy."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable


@dataclass(frozen=True, slots=True)
class SessionTradeOutcome:
    """Closed-trade facts required for session performance analysis."""

    session: str
    strategy: str
    pnl: Decimal
    r_multiple: Decimal
    tp1_hit: bool
    tp2_hit: bool
    tp3_hit: bool
    mfe: Decimal
    mae: Decimal


@dataclass(frozen=True, slots=True)
class SessionPerformance:
    """Aggregated metrics for one session/strategy bucket."""

    session: str
    strategy: str
    trades: int
    win_rate: Decimal
    profit_factor: Decimal | None
    average_r_multiple: Decimal
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    tp3_hit_rate: Decimal
    average_mfe: Decimal
    average_mae: Decimal
    recommendation: str | None


class SessionPerformanceEvaluator:
    """Compute descriptive metrics without changing production parameters."""

    minimum_sample_size = 30

    def evaluate(
        self, trades: Iterable[SessionTradeOutcome]
    ) -> tuple[SessionPerformance, ...]:
        """Return metrics by session and strategy, with small samples flagged."""
        grouped: dict[tuple[str, str], list[SessionTradeOutcome]] = {}
        for trade in trades:
            grouped.setdefault((trade.session, trade.strategy), []).append(trade)
        reports: list[SessionPerformance] = []
        for (session, strategy), bucket in sorted(grouped.items()):
            wins = [trade for trade in bucket if trade.pnl > 0]
            gross_profit = sum((trade.pnl for trade in wins), Decimal("0"))
            gross_loss = -sum(
                (trade.pnl for trade in bucket if trade.pnl < 0), Decimal("0")
            )
            reports.append(
                SessionPerformance(
                    session=session,
                    strategy=strategy,
                    trades=len(bucket),
                    win_rate=Decimal(len(wins)) / Decimal(len(bucket)),
                    profit_factor=(
                        gross_profit / gross_loss if gross_loss > 0 else None
                    ),
                    average_r_multiple=sum(
                        (trade.r_multiple for trade in bucket), Decimal("0")
                    )
                    / Decimal(len(bucket)),
                    tp1_hit_rate=self._rate(bucket, "tp1_hit"),
                    tp2_hit_rate=self._rate(bucket, "tp2_hit"),
                    tp3_hit_rate=self._rate(bucket, "tp3_hit"),
                    average_mfe=self._average(bucket, "mfe"),
                    average_mae=self._average(bucket, "mae"),
                    recommendation=(
                        None
                        if len(bucket) >= self.minimum_sample_size
                        else "Collect at least 30 closed trades before changing parameters."
                    ),
                )
            )
        return tuple(reports)

    @staticmethod
    def _rate(
        trades: list[SessionTradeOutcome], field_name: str
    ) -> Decimal:
        return Decimal(sum(getattr(trade, field_name) for trade in trades)) / Decimal(
            len(trades)
        )

    @staticmethod
    def _average(
        trades: list[SessionTradeOutcome], field_name: str
    ) -> Decimal:
        return sum(
            (getattr(trade, field_name) for trade in trades), Decimal("0")
        ) / Decimal(len(trades))
