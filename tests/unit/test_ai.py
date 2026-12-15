"""AI orchestration contract tests using provider fakes."""

from decimal import Decimal
from time import sleep

from pydantic import SecretStr

from app.ai.orchestrator import AIOrchestrator
from app.ai.prompt_manager import PromptManager
from app.ai.providers import GeminiClient
from app.ai.rate_limit import RateLimiter
from app.ai.schemas import AIResponseSchema, MarketContext


def _context() -> MarketContext:
    return MarketContext(
        symbol="XAUUSD",
        timeframe="M15",
        h1_context={"trend": "BULLISH"},
        m15_context={"structure": "BULLISH"},
        current_bid=Decimal("2000"),
        current_ask=Decimal("2001"),
        strategy_version="1.0.0",
    )


def _response() -> AIResponseSchema:
    return AIResponseSchema(
        symbol="XAUUSD",
        timeframe="M15",
        direction="BUY",
        market_bias="BULLISH",
        trend_confirmation=True,
        structure_confirmation=True,
        entry_zone={"min": "2000", "max": "2001"},
        stop_loss="1990",
        take_profit="2020",
        confidence=0.8,
        reasoning=["trend aligned"],
        invalidation_conditions=["structure breaks"],
        decision="VALIDATE",
    )


class FakeProvider:
    def __init__(self, name: str, delay: float = 0, model: str = "fake-model") -> None:
        self.name = name
        self.model = model
        self.delay = delay
        self.prompts: list[str] = []

    def analyze(self, prompt: str) -> AIResponseSchema:
        self.prompts.append(prompt)
        if self.delay:
            sleep(self.delay)
        return _response()


def test_multiple_providers_with_same_name_do_not_collide() -> None:
    analyst_a = FakeProvider("nvidia", model="mistralai/mistral-large-4-1t-a52b")
    analyst_b = FakeProvider("nvidia", model="nvidia/nemotron-3.5-super-vl-120b-a12b")

    result = AIOrchestrator((analyst_a, analyst_b)).analyze(_context())

    assert result.can_proceed
    assert len(result.providers) == 2
    assert result.providers[0].model == "mistralai/mistral-large-4-1t-a52b"
    assert result.providers[1].model == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert len(analyst_a.prompts) == 1
    assert len(analyst_b.prompts) == 1


def test_both_providers_receive_equivalent_prompt_and_validated_output() -> None:
    claude = FakeProvider("anthropic")
    gpt = FakeProvider("openai")

    result = AIOrchestrator((claude, gpt)).analyze(_context())

    assert result.can_proceed
    assert claude.prompts == gpt.prompts == [result.prompt]
    assert all(item.response is not None for item in result.providers)


def test_timeout_fails_closed() -> None:
    slow = FakeProvider("anthropic", delay=0.05)

    result = AIOrchestrator((slow,), timeout_seconds=0.001).analyze(_context())

    assert not result.can_proceed
    assert result.providers[0].error == "provider timeout"


def test_prompt_contains_no_credentials() -> None:
    prompt = PromptManager().build(_context())

    assert "api_key" not in prompt.lower()
    assert "password" not in prompt.lower()
    assert "REQUIRED_JSON_SCHEMA" in prompt
    assert "entry_zone" in prompt


def test_gemini_client_validates_structured_response(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def read(self) -> bytes:
            import json

            return json.dumps(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": _response().model_dump_json()}]
                            }
                        }
                    ]
                }
            ).encode()

    def fake_urlopen(request, timeout):
        import json

        assert request.headers["X-goog-api-key"] == "test-key"
        assert timeout == 5
        config = json.loads(request.data)["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert config["responseJsonSchema"] == AIResponseSchema.model_json_schema()
        assert "responseSchema" not in config
        return FakeResponse()

    monkeypatch.setattr("app.ai.providers.urlopen", fake_urlopen)

    response = GeminiClient(SecretStr("test-key"), timeout_seconds=5).analyze(
        "market prompt"
    )

    assert response == _response()


def test_rate_limiter_rejects_invalid_configuration() -> None:
    import pytest

    with pytest.raises(ValueError, match="rate-limit"):
        RateLimiter(0)


def test_response_validator_rejects_invalid_or_incomplete_validate_levels() -> None:
    import pytest

    from app.ai.response_validator import ResponseValidator

    validator = ResponseValidator()
    # Valid response passes
    assert validator.validate(_response()) == _response()

    # Zero stop_loss with VALIDATE is rejected
    bad_zero = _response().model_copy(update={"stop_loss": Decimal("0")})
    with pytest.raises(ValueError, match="positive entry, SL, and TP"):
        validator.validate(bad_zero)

    # NEUTRAL direction with VALIDATE is rejected
    bad_neutral = _response().model_copy(update={"direction": "NEUTRAL"})
    with pytest.raises(ValueError, match="BUY or SELL"):
        validator.validate(bad_neutral)

    # Inverted BUY stop_loss above entry is rejected
    bad_inverted = _response().model_copy(update={"stop_loss": Decimal("2010")})
    with pytest.raises(ValueError, match="BUY levels"):
        validator.validate(bad_inverted)
