"""Prometheus metrics with a small application-facing API."""

from prometheus_client import Counter, Gauge, Histogram

_SIGNAL_DECISIONS = Counter(
    "trading_signal_decisions_total",
    "Signal decisions by outcome",
    ["decision"],
)
_PROVIDER_FAILURES = Counter(
    "trading_ai_provider_failures_total",
    "AI provider failures",
    ["provider"],
)
_DATA_AGE_SECONDS = Gauge(
    "trading_market_data_age_seconds",
    "Age of latest validated market data",
    ["symbol", "timeframe"],
)
_RISK_REJECTIONS = Counter(
    "trading_risk_rejections_total",
    "Risk Engine rejections",
    ["reason"],
)
_JOB_DURATION_SECONDS = Histogram(
    "trading_job_duration_seconds",
    "Background job duration",
    ["job"],
)
_LIFECYCLE_EVENTS = Counter(
    "trading_signal_lifecycle_events_total",
    "Signal and trade lifecycle events",
    ["event_type"],
)
_AI_PROVIDER_LATENCY_SECONDS = Histogram(
    "trading_ai_provider_latency_seconds",
    "AI provider inference latency in seconds",
    ["provider", "model"],
)
_MT5_COLLECTION_ERRORS = Counter(
    "trading_mt5_collection_errors_total",
    "MT5 market-data collection and connectivity errors",
    ["component"],
)


class TradingMetrics:
    """Named metrics for the critical signal pipeline."""

    def __init__(self) -> None:
        self.signal_decisions = _SIGNAL_DECISIONS
        self.provider_failures = _PROVIDER_FAILURES
        self.data_age_seconds = _DATA_AGE_SECONDS
        self.risk_rejections = _RISK_REJECTIONS
        self.job_duration_seconds = _JOB_DURATION_SECONDS
        self.lifecycle_events = _LIFECYCLE_EVENTS
        self.ai_provider_latency_seconds = _AI_PROVIDER_LATENCY_SECONDS
        self.mt5_collection_errors = _MT5_COLLECTION_ERRORS
