"""Quantitative strategy evaluation and multi-metric backtesting engine."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.backtesting.engine import BacktestEngine
from app.backtesting.types import (
    BacktestConfig,
    BacktestSignal,
    BacktestTrade,
)


@dataclass(frozen=True, slots=True)
class ComprehensiveStrategyMetrics:
    """Full quantitative performance profile for an algorithmic strategy."""

    strategy_name: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    break_even_trades: int
    win_rate_percent: float
    profit_factor: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown_amount: float
    max_drawdown_percent: float
    expectancy_r: float
    total_net_pnl: float
    average_r_multiple: float


class StrategyEvaluator:
    """Run backtests and compute rigorous financial and risk-adjusted metrics."""

    def __init__(self, config: BacktestConfig) -> None:
        self._engine = BacktestEngine(config)

    def evaluate_strategy(
        self,
        strategy_name: str,
        candles: pd.DataFrame,
        signals: Sequence[BacktestSignal],
    ) -> tuple[ComprehensiveStrategyMetrics, list[BacktestTrade]]:
        """Execute causal simulation and calculate comprehensive performance profile."""
        all_trades, _ = self._engine.run(candles, list(signals))
        trades = [trade for trade in all_trades if trade.outcome != "AMBIGUOUS"]

        if not trades:
            return ComprehensiveStrategyMetrics(
                strategy_name=strategy_name,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                break_even_trades=0,
                win_rate_percent=0.0,
                profit_factor=0.0,
                sharpe_ratio=0.0,
                sortino_ratio=0.0,
                max_drawdown_amount=0.0,
                max_drawdown_percent=0.0,
                expectancy_r=0.0,
                total_net_pnl=0.0,
                average_r_multiple=0.0,
            ), all_trades

        pnls = [float(t.pnl) for t in trades]
        r_multiples = [float(t.r_multiple) for t in trades]

        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        evens = [p for p in pnls if p == 0]

        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        profit_factor = (
            gross_profit / gross_loss
            if gross_loss > 0
            else (999.0 if gross_profit > 0 else 0.0)
        )

        win_rate = (len(wins) / len(trades)) * 100.0

        # Drawdown calculation
        cumulative_pnl = np.cumsum(pnls)
        peak = np.maximum.accumulate(cumulative_pnl)
        drawdowns = peak - cumulative_pnl
        max_dd_amount = float(np.max(drawdowns)) if len(drawdowns) > 0 else 0.0
        max_dd_percent = (
            (max_dd_amount / float(np.max(peak))) * 100.0 if np.max(peak) > 0 else 0.0
        )

        # Sharpe & Sortino calculation
        returns_series = pd.Series(r_multiples)
        mean_return = float(returns_series.mean())
        std_return = (
            float(returns_series.std(ddof=1)) if len(returns_series) > 1 else 0.0
        )
        sharpe = (mean_return / std_return) * math.sqrt(252) if std_return > 0 else 0.0

        downside_returns = [r for r in r_multiples if r < 0]
        downside_std = (
            float(pd.Series(downside_returns).std(ddof=1))
            if len(downside_returns) > 1
            else 0.0
        )
        sortino = (
            (mean_return / downside_std) * math.sqrt(252) if downside_std > 0 else 0.0
        )

        # Expectancy in R: (Win_Rate * Avg_Win_R) - (Loss_Rate * Avg_Loss_R)
        avg_r = float(np.mean(r_multiples))
        win_rate_frac = len(wins) / len(trades)
        loss_rate_frac = len(losses) / len(trades)
        avg_win_r = (
            float(np.mean([t.r_multiple for t in trades if t.pnl > 0])) if wins else 0.0
        )
        avg_loss_r = (
            abs(float(np.mean([t.r_multiple for t in trades if t.pnl < 0])))
            if losses
            else 0.0
        )
        expectancy_r = (win_rate_frac * avg_win_r) - (loss_rate_frac * avg_loss_r)

        metrics = ComprehensiveStrategyMetrics(
            strategy_name=strategy_name,
            total_trades=len(trades),
            winning_trades=len(wins),
            losing_trades=len(losses),
            break_even_trades=len(evens),
            win_rate_percent=round(win_rate, 2),
            profit_factor=round(profit_factor, 2),
            sharpe_ratio=round(sharpe, 2),
            sortino_ratio=round(sortino, 2),
            max_drawdown_amount=round(max_dd_amount, 2),
            max_drawdown_percent=round(max_dd_percent, 2),
            expectancy_r=round(expectancy_r, 2),
            total_net_pnl=round(sum(pnls), 2),
            average_r_multiple=round(avg_r, 2),
        )

        return metrics, all_trades
