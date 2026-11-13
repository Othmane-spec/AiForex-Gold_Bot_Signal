"""Fail-closed fallback resolution for independent analyst roles."""

from app.ai.base_provider import BaseAIProvider


class FallbackManager:
    """Select primary or fallback providers ensuring independent analyst roles."""

    def __init__(
        self,
        fallback_provider: BaseAIProvider | None = None,
        *,
        fallback_provider_b: BaseAIProvider | None = None,
        role_fallbacks: dict[str, BaseAIProvider] | None = None,
        enabled: bool = True,
    ) -> None:
        self._fallback_provider = fallback_provider
        self._fallback_provider_b = fallback_provider_b
        self._role_fallbacks = role_fallbacks or {}
        self._enabled = enabled
        self._assigned_fallbacks: set[str] = set()

    def reset_turn(self) -> None:
        """Reset turn tracking for assigned fallback providers."""
        self._assigned_fallbacks.clear()

    def resolve(
        self,
        primary: BaseAIProvider,
        primary_failed: bool,
    ) -> BaseAIProvider | None:
        """Return an independent fallback only when explicitly enabled and configured."""
        if not primary_failed:
            return primary
        if not self._enabled:
            return None

        # Check role-specific or primary mapping
        candidate: BaseAIProvider | None = None
        key = f"{primary.name}:{primary.model}"
        if key in self._role_fallbacks:
            candidate = self._role_fallbacks[key]
        elif primary.model in self._role_fallbacks:
            candidate = self._role_fallbacks[primary.model]
        elif primary.name in self._role_fallbacks:
            candidate = self._role_fallbacks[primary.name]
        elif (
            self._fallback_provider is not None
            and f"{self._fallback_provider.name}:{self._fallback_provider.model}"
            not in self._assigned_fallbacks
        ):
            candidate = self._fallback_provider
        elif self._fallback_provider_b is not None:
            candidate = self._fallback_provider_b

        if candidate is None:
            return None

        # Enforce that the exact same fallback provider/model cannot be assigned twice in one turn
        candidate_key = f"{candidate.name}:{candidate.model}"
        if candidate_key in self._assigned_fallbacks:
            return None

        self._assigned_fallbacks.add(candidate_key)
        return candidate
