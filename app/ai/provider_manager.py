"""Provider selection and health metadata."""

from app.ai.base_provider import BaseAIProvider


class ProviderManager:
    """Resolve configured providers without coupling the strategy to one vendor."""

    def __init__(self, providers: tuple[BaseAIProvider, ...]) -> None:
        if not providers:
            raise ValueError("at least one AI provider is required")
        self._providers: dict[str, BaseAIProvider] = {}
        for provider in providers:
            if provider.name not in self._providers:
                self._providers[provider.name] = provider
            self._providers[provider.model] = provider
            self._providers[f"{provider.name}:{provider.model}"] = provider

    def get(self, name: str) -> BaseAIProvider:
        """Return a configured provider or raise an explicit configuration error."""
        try:
            return self._providers[name]
        except KeyError as exc:
            raise ValueError(f"AI provider is not configured: {name}") from exc

    def available(self) -> tuple[str, ...]:
        """Return configured provider names in registration order."""
        return tuple(self._providers)

