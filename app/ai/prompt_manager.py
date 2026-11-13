"""Versioned, credential-free prompt construction."""

import json

from app.ai.schemas import AIResponseSchema, MarketContext


class PromptManager:
    """Build the same prompt payload for both independent providers."""

    version = "1.0.0"

    def __init__(self) -> None:
        self._schema_json = json.dumps(
            AIResponseSchema.model_json_schema(),
            indent=2,
            sort_keys=True,
        )

    def build(self, context: MarketContext) -> str:
        """Serialize only the approved market context and instructions."""
        return (
            "You are an expert quantitative trading analyst.\n"
            "Analyze the provided Forex/Gold market context and return a valid JSON object matching the required schema.\n"
            "Rules:\n"
            "1. Output valid JSON only, without markdown fences or extra prose.\n"
            "2. Strictly respect the JSON schema below.\n"
            "3. Do not invent missing data and do not assume profitability.\n"
            "4. Decision must be 'VALIDATE' if setup is confirmed and levels are valid, or 'NO_TRADE'.\n\n"
            f"REQUIRED_JSON_SCHEMA={self._schema_json}\n\n"
            f"PROMPT_VERSION={self.version}\n"
            f"MARKET_CONTEXT={context.model_dump_json()}"
        )
