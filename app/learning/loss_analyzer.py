"""Forensic loss analyzer for completed losing trades."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
import pandas as pd

from app.learning.types import ForensicLossReport


class ForensicLossAnalyzer:
    """Performs deep empirical inspection on losing trades using actual candles."""

    def analyze_trade(
        self,
        *,
        trade_id: str,
        signal_id: str,
        symbol: str,
        direction: str,
        strategy_name: str,
        session_name: str,
        opened_at: datetime,
        closed_at: datetime,
        entry_price: Decimal,
        stop_loss: Decimal,
        realized_r: Decimal,
        m15_candles: pd.DataFrame,
        h1_candles: pd.DataFrame | None = None,
    ) -> ForensicLossReport:
        """Inspect candles around execution and classify primary and secondary failure factors."""
        norm_dir = direction.upper()
        entry_float = float(entry_price)
        sl_float = float(stop_loss)
        sl_dist = abs(entry_float - sl_float)

        # 1. Compute MFE and MAE from candles during the trade lifetime
        trade_candles = m15_candles[
            (m15_candles.index >= opened_at) & (m15_candles.index <= closed_at)
        ]
        if trade_candles.empty:
            # Fallback to nearest bars if exact range is small
            trade_candles = m15_candles[m15_candles.index >= opened_at].head(5)

        if not trade_candles.empty:
            highs = trade_candles["high"].tolist()
            lows = trade_candles["low"].tolist()
            if norm_dir == "BUY":
                mfe = max(highs) - entry_float if highs else 0.0
                mae = entry_float - min(lows) if lows else 0.0
            else:
                mfe = entry_float - min(lows) if lows else 0.0
                mae = max(highs) - entry_float if highs else 0.0
        else:
            mfe = 0.0
            mae = sl_dist

        # 2. Compute ATR(14) from preceding 14 M15 candles before opened_at
        preceding = m15_candles[m15_candles.index <= opened_at].tail(15)
        if len(preceding) >= 2:
            tr_list = []
            for i in range(1, len(preceding)):
                c_prev = preceding["close"].iloc[i - 1]
                h_cur = preceding["high"].iloc[i]
                l_cur = preceding["low"].iloc[i]
                tr = max(h_cur - l_cur, abs(h_cur - c_prev), abs(l_cur - c_prev))
                tr_list.append(tr)
            atr_float = sum(tr_list) / len(tr_list) if tr_list else 10.0
        else:
            atr_float = 10.0

        atr_val = Decimal(str(round(atr_float, 2)))
        sl_dist_dec = Decimal(str(round(sl_dist, 2)))
        sl_to_atr = sl_dist_dec / (atr_val if atr_val > 0 else Decimal("1"))

        # 3. Factor Classification
        contributing_factors: list[str] = []

        # Factor A: Weekend Hold
        if opened_at.weekday() == 4 and opened_at.hour >= 18:
            contributing_factors.append("WEEKEND_HOLD")
        elif (closed_at - opened_at).total_seconds() > 48 * 3600:
            contributing_factors.append("WEEKEND_HOLD")

        # Factor B: Illiquid Session Rollover Hours (21:00 - 23:30 UTC)
        if opened_at.hour in {21, 22, 23} and (opened_at.hour != 23 or opened_at.minute < 30):
            contributing_factors.append("SESSION_ILLIQUID_HOURS")

        # Factor C: Volatility Noise SL (SL too close for Gold M15)
        if sl_to_atr < Decimal("1.10"):
            contributing_factors.append("VOLATILITY_NOISE_SL")

        # Factor D: Late Entry Extension
        if len(preceding) >= 10:
            ema20 = preceding["close"].ewm(span=20, adjust=False).mean().iloc[-1]
            dist_to_ema = abs(entry_float - ema20)
            if dist_to_ema > 1.8 * atr_float:
                contributing_factors.append("LATE_ENTRY")

        # Factor E: Counter-Trend Trap
        if h1_candles is not None and len(h1_candles) >= 50:
            h1_pre = h1_candles[h1_candles.index <= opened_at]
            if len(h1_pre) >= 50:
                h1_ema50 = h1_pre["close"].ewm(span=50, adjust=False).mean().iloc[-1]
                h1_close = h1_pre["close"].iloc[-1]
                if norm_dir == "BUY" and h1_close < h1_ema50:
                    contributing_factors.append("COUNTER_TREND_TRAP")
                elif norm_dir == "SELL" and h1_close > h1_ema50:
                    contributing_factors.append("COUNTER_TREND_TRAP")

        # Factor F: False Breakout / Quick Trap (stopped out in <= 2 bars with high MAE)
        if len(trade_candles) <= 2 and mae >= sl_dist * 0.95:
            contributing_factors.append("FALSE_BREAKOUT_TRAP")

        if not contributing_factors:
            contributing_factors.append("NORMAL_VARIANCE")

        primary_factor = contributing_factors[0]

        evidence = {
            "atr_14": float(atr_val),
            "sl_distance": float(sl_dist_dec),
            "sl_to_atr_ratio": float(sl_to_atr),
            "mfe_points": round(mfe, 2),
            "mae_points": round(mae, 2),
            "bars_held": len(trade_candles),
            "opened_utc": opened_at.isoformat(),
            "closed_utc": closed_at.isoformat(),
        }

        return ForensicLossReport(
            trade_id=trade_id,
            signal_id=signal_id,
            symbol=symbol,
            direction=norm_dir,
            strategy_name=strategy_name,
            session_name=session_name,
            opened_at=opened_at,
            closed_at=closed_at,
            entry_price=entry_price,
            stop_loss=stop_loss,
            mfe=Decimal(str(round(mfe, 2))),
            mae=Decimal(str(round(mae, 2))),
            realized_r=realized_r,
            sl_distance_points=sl_dist_dec,
            atr_at_entry=atr_val,
            sl_to_atr_ratio=sl_to_atr.quantize(Decimal("0.01")),
            primary_failure_factor=primary_factor,
            contributing_factors=tuple(contributing_factors),
            evidence=evidence,
        )
