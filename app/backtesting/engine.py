"""Causal historical backtesting engine."""

import hashlib
import json
from dataclasses import fields
from decimal import Decimal
from typing import Any, Final, cast

import pandas as pd

from app.backtesting.types import (
    BacktestConfig,
    BacktestMetrics,
    BacktestReport,
    BacktestSignal,
    BacktestTrade,
)
from app.backtesting.walk_forward import chronological_split

OHLC_COLUMNS: Final = frozenset({"open", "high", "low", "close"})


class BacktestEngine:
    """Simulate trades using only candles after each signal."""

    def __init__(self, config: BacktestConfig) -> None:
        self._validate_config(config)
        self._config = config

    def run(
        self, candles: pd.DataFrame, signals: list[BacktestSignal]
    ) -> tuple[list[BacktestTrade], BacktestMetrics]:
        """Run a deterministic backtest with explicit cost assumptions."""
        self._validate_candles(candles)
        trades = [
            trade
            for signal in sorted(signals, key=lambda item: item.generated_at)
            if (trade := self._simulate_signal(candles, signal)) is not None
        ]
        return trades, calculate_metrics(trades, signal_count=len(signals))

    def run_report(
        self, candles: pd.DataFrame, signals: list[BacktestSignal]
    ) -> BacktestReport:
        """Run a backtest and return a reproducible report."""
        trades, metrics = self.run(candles, signals)
        return BacktestReport(
            config_fingerprint=self._config_fingerprint(),
            data_fingerprint=self._data_fingerprint(candles, signals),
            trades=tuple(trades),
            metrics=metrics,
            config=self._config,
            period_start=pd.Timestamp(candles.index[0]) if not candles.empty else None,
            period_end=pd.Timestamp(candles.index[-1]) if not candles.empty else None,
        )

    def run_holdout(
        self,
        candles: pd.DataFrame,
        signals: list[BacktestSignal],
        *,
        train_ratio: float = 0.7,
    ) -> tuple[BacktestReport, BacktestReport]:
        """Report on two chronological periods with independent trade lifecycles."""
        self._validate_candles(candles)
        training, validation = chronological_split(candles, train_ratio)
        validation_start = validation.index[0]
        train_signals = [
            signal for signal in signals if signal.generated_at < validation_start
        ]
        validation_signals = [
            signal for signal in signals if signal.generated_at >= validation_start
        ]
        return (
            self.run_report(training, train_signals),
            self.run_report(validation, validation_signals),
        )

    def _simulate_signal(
        self, candles: pd.DataFrame, signal: BacktestSignal
    ) -> BacktestTrade | None:
        if signal.direction not in {"BUY", "SELL"}:
            raise ValueError("backtest signal direction must be BUY or SELL")
        if not self._valid_volume(signal.volume):
            raise ValueError("signal volume violates broker constraints")
        if not all(
            self._valid_price(price)
            for price in (signal.entry, signal.stop_loss, signal.take_profit)
        ):
            raise ValueError("signal prices violate broker constraints")
        future = candles.loc[candles.index >= signal.generated_at]
        entry_window = future
        if signal.expires_at is not None:
            entry_window = future.loc[future.index <= signal.expires_at]
        touches = entry_window.loc[
            (entry_window["low"] <= signal.entry)
            & (entry_window["high"] >= signal.entry)
        ]
        if touches.empty:
            return None
        executed_entry = (
            signal.entry + self._config.spread / 2 + self._config.slippage
            if signal.direction == "BUY"
            else signal.entry - self._config.spread / 2 - self._config.slippage
        )
        active = future.loc[future.index >= touches.index[0]]
        exit_price, closed_at, outcome = self._find_exit(active, signal)
        gross = (
            (
                (exit_price - executed_entry)
                if signal.direction == "BUY"
                else (executed_entry - exit_price)
            )
            * signal.volume
            * self._config.contract_size
        )
        commission = self._config.commission_per_volume * signal.volume
        pnl = gross - commission
        risk = (
            abs(executed_entry - signal.stop_loss)
            * signal.volume
            * self._config.contract_size
        )
        r_multiple = pnl / risk if risk > 0 else Decimal("0")
        return BacktestTrade(
            signal, executed_entry, exit_price, pnl, r_multiple, outcome, closed_at
        )

    @staticmethod
    def _find_exit(
        future: pd.DataFrame, signal: BacktestSignal
    ) -> tuple[Decimal, pd.Timestamp, str]:
        """Find the first exit, flagging cases where OHLC cannot order SL and TP."""
        for timestamp, row in future.iterrows():
            timestamp = pd.Timestamp(cast(Any, timestamp))
            high = Decimal(str(row["high"]))
            low = Decimal(str(row["low"]))
            if signal.direction == "BUY":
                if low <= signal.stop_loss:
                    outcome = "AMBIGUOUS" if high >= signal.take_profit else "LOSS"
                    return signal.stop_loss, timestamp, outcome
                if high >= signal.take_profit:
                    return signal.take_profit, timestamp, "WIN"
            else:
                if high >= signal.stop_loss:
                    outcome = "AMBIGUOUS" if low <= signal.take_profit else "LOSS"
                    return signal.stop_loss, timestamp, outcome
                if low <= signal.take_profit:
                    return signal.take_profit, timestamp, "WIN"
        timestamp = pd.Timestamp(future.index[-1])
        return Decimal(str(future.iloc[-1]["close"])), timestamp, "CLOSED"

    @staticmethod
    def _validate_candles(candles: pd.DataFrame) -> None:
        if not OHLC_COLUMNS.issubset(candles.columns):
            raise ValueError("backtest candles require OHLC columns")
        if not candles.index.is_monotonic_increasing:
            raise ValueError("backtest candles must be chronologically sorted")
        if not isinstance(candles.index, pd.DatetimeIndex):
            raise ValueError("backtest candles require a datetime index")
        if candles.index.tz is None:
            raise ValueError("backtest candle timestamps must be timezone-aware")
        if not candles.index.is_unique:
            raise ValueError("backtest candles must not contain duplicate timestamps")
        if candles[["open", "high", "low", "close"]].isna().any().any():
            raise ValueError("backtest candles must not contain missing OHLC values")

    @staticmethod
    def _validate_config(config: BacktestConfig) -> None:
        if config.initial_equity <= 0 or config.contract_size <= 0:
            raise ValueError("initial_equity and contract_size must be positive")
        if config.spread < 0 or config.commission_per_volume < 0 or config.slippage < 0:
            raise ValueError("backtest costs must not be negative")
        if config.volume_min < 0 or config.volume_max <= 0:
            raise ValueError("volume constraints must be positive")
        if config.volume_min > config.volume_max:
            raise ValueError("volume_min must not exceed volume_max")
        if config.volume_step < 0 or config.price_tick < 0:
            raise ValueError("broker steps must not be negative")

    def _valid_volume(self, volume: Decimal) -> bool:
        if volume < self._config.volume_min or volume > self._config.volume_max:
            return False
        if self._config.volume_step:
            units = (volume - self._config.volume_min) / self._config.volume_step
            if units != units.to_integral_value():
                return False
        return True

    def _valid_price(self, price: Decimal) -> bool:
        tick = self._config.price_tick
        return not tick or price % tick == 0

    def _config_fingerprint(self) -> str:
        payload = {
            field.name: str(getattr(self._config, field.name))
            for field in fields(self._config)
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _data_fingerprint(candles: pd.DataFrame, signals: list[BacktestSignal]) -> str:
        payload = {
            "candles": [
                [str(timestamp), *[str(value) for value in row]]
                for timestamp, row in candles.iterrows()
            ],
            "signals": [
                {
                    "generated_at": str(signal.generated_at),
                    "expires_at": str(signal.expires_at),
                    "direction": signal.direction,
                    "entry": str(signal.entry),
                    "stop_loss": str(signal.stop_loss),
                    "take_profit": str(signal.take_profit),
                    "volume": str(signal.volume),
                }
                for signal in signals
            ],
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()


def calculate_metrics(
    trades: list[BacktestTrade], *, signal_count: int | None = None
) -> BacktestMetrics:
    """Calculate required performance metrics without claiming profitability."""
    activated = len(trades)
    signal_count = activated if signal_count is None else signal_count
    activation_rate = Decimal(activated) / signal_count if signal_count else Decimal(0)
    trades = [trade for trade in trades if trade.outcome != "AMBIGUOUS"]
    ambiguous = activated - len(trades)
    if not trades:
        return BacktestMetrics(
            Decimal("0"),
            Decimal("0"),
            Decimal("0"),
            Decimal("0"),
            Decimal("0"),
            Decimal("0"),
            0,
            activation_rate=activation_rate,
            ambiguous_trades=ambiguous,
        )
    wins = [trade.pnl for trade in trades if trade.pnl > 0]
    losses = [abs(trade.pnl) for trade in trades if trade.pnl < 0]
    total = sum((trade.pnl for trade in trades), Decimal("0"))
    equity = Decimal("0")
    peak = Decimal("0")
    maximum_drawdown = Decimal("0")
    for trade in trades:
        equity += trade.pnl
        peak = max(peak, equity)
        maximum_drawdown = max(maximum_drawdown, peak - equity)
    gross_loss = sum(losses, Decimal("0"))
    return BacktestMetrics(
        win_rate=Decimal(len(wins)) / Decimal(len(trades)),
        profit_factor=sum(wins, Decimal("0")) / gross_loss
        if gross_loss
        else Decimal("0"),
        expectancy=total / Decimal(len(trades)),
        maximum_drawdown=maximum_drawdown,
        average_win=sum(wins, Decimal("0")) / Decimal(len(wins))
        if wins
        else Decimal("0"),
        average_loss=sum(losses, Decimal("0")) / Decimal(len(losses))
        if losses
        else Decimal("0"),
        total_trades=len(trades),
        activation_rate=activation_rate,
        ambiguous_trades=ambiguous,
        net_r=sum((trade.r_multiple for trade in trades), Decimal(0)),
    )
