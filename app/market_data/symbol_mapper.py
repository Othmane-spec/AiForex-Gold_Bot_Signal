"""Explicit canonical-to-broker symbol mapping."""

from collections.abc import Mapping

from app.market_data.errors import SymbolMappingError


class SymbolMapper:
    """Resolve canonical instruments without guessing broker suffixes."""

    def __init__(self, mappings: Mapping[str, str]) -> None:
        normalized = {
            canonical.strip().upper(): broker.strip()
            for canonical, broker in mappings.items()
        }
        if any(not canonical or not broker for canonical, broker in normalized.items()):
            raise ValueError("symbol mappings must contain non-empty names")
        if len(set(normalized.values())) != len(normalized):
            raise ValueError("broker symbols must map to only one canonical symbol")
        self._mappings = normalized

    def resolve(self, canonical_symbol: str) -> str:
        """Resolve a canonical symbol or fail rather than guessing."""
        key = canonical_symbol.strip().upper()
        try:
            return self._mappings[key]
        except KeyError as exc:
            raise SymbolMappingError(
                f"no broker mapping configured for {canonical_symbol!r}"
            ) from exc

    def all_mappings(self) -> dict[str, str]:
        """Return a defensive copy of configured mappings."""
        return dict(self._mappings)
