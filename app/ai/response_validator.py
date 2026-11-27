"""Centralized validation for provider responses."""

from decimal import Decimal

from app.ai.schemas import AIResponseSchema


class ResponseValidator:
    """Validate and normalize provider output before consensus."""

    def validate(self, response: AIResponseSchema) -> AIResponseSchema:
        """Revalidate a response and reject incomplete or invalid trade levels."""
        validated = AIResponseSchema.model_validate(response.model_dump())

        if not any(item.strip() for item in validated.reasoning):
            raise ValueError("invalid response: reasoning must not be blank")
        if not any(item.strip() for item in validated.invalidation_conditions):
            raise ValueError(
                "invalid response: invalidation_conditions must not be blank"
            )

        if validated.decision == "VALIDATE":
            if validated.direction not in {"BUY", "SELL"}:
                raise ValueError(
                    "invalid response: VALIDATE decision requires BUY or SELL direction"
                )
            entry_min = validated.entry_zone.min
            entry_max = validated.entry_zone.max
            stop_loss = validated.stop_loss
            take_profit = validated.take_profit
            if (
                entry_min <= Decimal("0")
                or entry_max < entry_min
                or stop_loss <= Decimal("0")
                or take_profit <= Decimal("0")
            ):
                raise ValueError(
                    "invalid response: VALIDATE requires positive entry, SL, and TP"
                )
            if validated.direction == "BUY" and not (
                stop_loss < entry_min and take_profit > entry_max
            ):
                raise ValueError(
                    "invalid response: BUY levels must satisfy "
                    "stop_loss < entry_min and take_profit > entry_max"
                )
            if validated.direction == "SELL" and not (
                stop_loss > entry_max and take_profit < entry_min
            ):
                raise ValueError(
                    "invalid response: SELL levels must satisfy "
                    "stop_loss > entry_max and take_profit < entry_min"
                )

        return validated
