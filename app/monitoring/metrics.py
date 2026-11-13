"""Prometheus metrics with a small application-facing API."""

from prometheus_client import Counter, Gauge, Histogram


class TradingMetrics:
    """Named metrics for the critical signal pipeline."""

    def __init__(self) -> None:
        self.signal_decisions = Counter(
            "trading_signal_decisions_total",
            "Signal decisions by outcome",
            ["decision"],
        )
        self.provider_failures = Counter(
            "trading_ai_provider_failures_total",
            "AI provider failures",
            ["provider"],
        )
        self.data_age_seconds = Gauge(
            "trading_market_data_age_seconds",
            "Age of latest validated market data",
            ["symbol", "timeframe"],
        )
        self.risk_rejections = Counter(
            "trading_risk_rejections_total",
            "Risk Engine rejections",
            ["reason"],
        )
        self.job_duration_seconds = Histogram(
            "trading_job_duration_seconds",
            "Background job duration",
            ["job"],
        )
