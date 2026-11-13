"""Centralized validation for provider responses."""

from app.ai.schemas import AIResponseSchema


class ResponseValidator:
    """Validate and normalize provider output before consensus."""

    def validate(self, response: AIResponseSchema) -> AIResponseSchema:
        """Revalidate a response using the canonical Pydantic schema."""
        return AIResponseSchema.model_validate(response.model_dump())

