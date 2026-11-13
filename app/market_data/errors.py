"""Market data errors with explicit failure semantics."""


class MarketDataError(RuntimeError):
    """Base error for unavailable or invalid market data."""


class MT5ConnectionError(MarketDataError):
    """Raised when the MT5 terminal cannot be initialized or reached."""


class SymbolMappingError(MarketDataError):
    """Raised when a canonical instrument has no explicit broker mapping."""


class DataValidationError(MarketDataError):
    """Raised when market data violates a required invariant."""


class CollectionInProgressError(MarketDataError):
    """Raised when another collection is already running for the same key."""


class MarketDataUnavailableError(MarketDataError):
    """Raised when no fresh completed candle is available."""


class MarketDataGapError(DataValidationError):
    """Raised when expected candle intervals are missing."""
