"""Statistical pattern detector for recurring loss failure modes."""

from collections import Counter
from decimal import Decimal
from typing import Sequence

from app.learning.types import DetectedPattern, ForensicLossReport


class PatternDetector:
    """Identifies recurring loss patterns with strict sample support validation."""

    MINIMUM_SIGNIFICANT_SAMPLE: int = 15

    _FACTOR_DESCRIPTIONS = {
        "WEEKEND_HOLD": (
            "Trades held through the Friday close, exposed to weekend swap and Sunday gap risk.",
            "Implement a mandatory Friday close rule (e.g. flatten open trades by 20:30 UTC Friday).",
        ),
        "SESSION_ILLIQUID_HOURS": (
            "Trades taken during the illiquid 21:00 - 23:30 UTC rollover window when spreads widen.",
            "Enforce a session blackout buffer during the Asian rollover (21:00 - 23:30 UTC).",
        ),
        "VOLATILITY_NOISE_SL": (
            "Stop loss distance is smaller than 1.1x ATR(14), causing premature exits on market noise.",
            "Increase minimum Stop Loss buffer to at least 1.3x - 1.5x ATR(14) on XAUUSD.",
        ),
        "LATE_ENTRY": (
            "Entries triggered after excessive extension (> 1.8x ATR) from key moving averages.",
            "Tighten pullback tolerance: reject signals where distance to EMA20 exceeds 1.5x ATR.",
        ),
        "COUNTER_TREND_TRAP": (
            "M15 signals executed against higher-timeframe H1 EMA50 trend direction.",
            "Enforce strict higher-timeframe alignment filter: only BUY when H1 Close > EMA50.",
        ),
        "FALSE_BREAKOUT_TRAP": (
            "Rapid stop outs (<= 2 bars) caused by liquidity sweep reversals without follow-through.",
            "Require a closed M15 candle with body ratio >= 60% beyond breakout level before entry.",
        ),
        "NORMAL_VARIANCE": (
            "Statistically normal variance within strategy parameters.",
            "Maintain current risk management parameters.",
        ),
    }

    def detect_patterns(
        self, loss_reports: Sequence[ForensicLossReport]
    ) -> tuple[DetectedPattern, ...]:
        """Aggregate loss reports into statistically validated recurring patterns."""
        if not loss_reports:
            return ()

        total_losses = len(loss_reports)
        factor_counts: Counter[str] = Counter()
        factor_strategies: dict[str, set[str]] = {}
        factor_sessions: dict[str, set[str]] = {}

        for report in loss_reports:
            for factor in report.contributing_factors:
                factor_counts[factor] += 1
                factor_strategies.setdefault(factor, set()).add(report.strategy_name)
                factor_sessions.setdefault(factor, set()).add(report.session_name)

        patterns: list[DetectedPattern] = []
        for factor, count in factor_counts.most_common():
            corr_pct = (Decimal(count) / Decimal(total_losses) * Decimal("100")).quantize(
                Decimal("0.1")
            )
            is_significant = count >= self.MINIMUM_SIGNIFICANT_SAMPLE
            desc, rec = self._FACTOR_DESCRIPTIONS.get(
                factor,
                (
                    f"Recurring failure mode under condition: {factor}",
                    "Collect further data before modifying production parameters.",
                ),
            )
            if not is_significant:
                rec_text = (
                    f"Sample support insufficient ({count}/{self.MINIMUM_SIGNIFICANT_SAMPLE} required). "
                    f"Status: MONITORING. {rec}"
                )
            else:
                rec_text = f"Actionable pattern ({count} trades): {rec}"

            patterns.append(
                DetectedPattern(
                    pattern_id=f"PAT-{factor}",
                    name=factor.replace("_", " ").title(),
                    description=desc,
                    sample_support=count,
                    correlation_pct=corr_pct,
                    is_statistically_significant=is_significant,
                    affected_strategies=tuple(sorted(factor_strategies.get(factor, set()))),
                    affected_sessions=tuple(sorted(factor_sessions.get(factor, set()))),
                    recommendation_summary=rec_text,
                )
            )

        return tuple(patterns)
