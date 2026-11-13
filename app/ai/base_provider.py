"""Provider-independent contract for market analysis providers."""

from typing import Protocol

from app.ai.schemas import AIResponseSchema


class BaseAIProvider(Protocol):
    """Common synchronous contract implemented by every AI adapter."""

    name: str
    model: str

    def analyze(self, prompt: str) -> AIResponseSchema:
        """Analyze a credential-free market prompt."""

