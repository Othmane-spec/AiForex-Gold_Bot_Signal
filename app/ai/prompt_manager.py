"""Versioned, credential-free prompt construction."""

import json

from app.ai.schemas import AIResponseSchema, MarketContext


class PromptManager:
    """Build the same prompt payload for both independent providers."""

    version = "2.0.0"

    def __init__(self) -> None:
        self._schema_json = json.dumps(
            AIResponseSchema.model_json_schema(),
            indent=2,
            sort_keys=True,
        )

    def build(self, context: MarketContext) -> str:
        """Serialize approved market context and anti-anchoring instructions."""
        return (
            "You are an independent quantitative Forex/Gold (XAUUSD) risk analyst.\n"
            "Your role is to provide an independent second opinion on the raw market "
            "data BEFORE judging any proposed trade parameters.\n"
            "Analyze H1/M15 market context, quantitative indicators, volatility, "
            "spread-to-ATR cost, session liquidity, and news_context independently, "
            "then return a valid JSON object matching the required schema.\n"
            "Rules:\n"
            "1. Output valid JSON only, without markdown fences or extra prose.\n"
            "2. Strictly respect the JSON schema below.\n"
            "3. Do not invent missing data and do not assume profitability.\n"
            "4. Form your own market_bias, trend_confirmation, and "
            "structure_confirmation strictly from h1_context, m15_context, "
            "market_metrics, and news_context.\n"
            "5. Do NOT copy or paraphrase external summary text, and do NOT cite any "
            "external numeric score out of 100.\n"
            "6. Explicitly assess in reasoning: (a) H1 vs M15 trend/momentum "
            "alignment (EMAs, RSI, MACD, ADX if present), (b) stop-loss quality "
            "relative to ATR and swing structure, (c) spread/ATR friction and news "
            "risk, and (d) any structural contradiction or exhaustion signal.\n"
            "7. Provide concrete price-level invalidation_conditions.\n"
            "8. If deterministic_setup is present, set decision to 'VALIDATE' only "
            "when direction, entry_zone, stop_loss, take_profit, and risk_reward are "
            "structurally sound and free of news/volatility red flags; otherwise set "
            "decision to 'NO_TRADE'.\n\n"
            f"REQUIRED_JSON_SCHEMA={self._schema_json}\n\n"
            f"PROMPT_VERSION={self.version}\n"
            f"MARKET_CONTEXT={context.model_dump_json()}"
        )
