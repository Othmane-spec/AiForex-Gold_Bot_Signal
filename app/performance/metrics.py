"""Pure performance metric calculations from persisted trade records."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class MetricTrade:
    outcome: str
    realized_r: Decimal
    realized_pnl: Decimal | None = None


def calculate_metrics(trades: Iterable[MetricTrade]) -> dict[str, Decimal | int]:
    """Return conservative aggregate metrics; open/expired trades are excluded."""
    trades = list(trades)
    completed = [
        t for t in trades if t.outcome in {"WIN", "LOSS", "BREAK_EVEN", "PARTIAL_WIN"}
    ]
    wins = [
        t for t in completed if t.outcome in {"WIN", "PARTIAL_WIN"} and t.realized_r > 0
    ]
    losses = [t for t in completed if t.realized_r < 0]
    gross_profit = sum(
        (t.realized_pnl for t in wins if t.realized_pnl is not None), Decimal("0")
    )
    gross_loss = abs(
        sum(
            (t.realized_pnl for t in losses if t.realized_pnl is not None), Decimal("0")
        )
    )
    cumulative = Decimal("0")
    peak = Decimal("0")
    drawdown = Decimal("0")
    for trade in completed:
        cumulative += trade.realized_r
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    total = len(completed)
    return {
        "total_trades": total,
        "wins": sum(1 for t in completed if t.outcome == "WIN"),
        "losses": sum(1 for t in completed if t.outcome == "LOSS"),
        "break_even": sum(1 for t in completed if t.outcome == "BREAK_EVEN"),
        "partial_wins": sum(1 for t in completed if t.outcome == "PARTIAL_WIN"),
        "win_rate": (Decimal(len(wins)) / Decimal(total) * Decimal("100"))
        if total
        else Decimal("0"),
        "net_r": sum((t.realized_r for t in completed), Decimal("0")),
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": gross_profit / gross_loss if gross_loss else Decimal("0"),
        "average_r": sum((t.realized_r for t in completed), Decimal("0"))
        / Decimal(total)
        if total
        else Decimal("0"),
        "maximum_drawdown_r": drawdown,
        "expectancy_r": sum((t.realized_r for t in completed), Decimal("0"))
        / Decimal(total)
        if total
        else Decimal("0"),
        "open_trades": sum(1 for t in trades if t.outcome == "OPEN"),
        "expired_signals": sum(1 for t in trades if t.outcome == "EXPIRED"),
        "cancelled_trades": sum(1 for t in trades if t.outcome == "CANCELLED"),
    }
