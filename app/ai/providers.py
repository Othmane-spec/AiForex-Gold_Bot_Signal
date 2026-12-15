"""Provider-specific AI adapters."""

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import SecretStr

from app.ai.base_provider import BaseAIProvider
from app.ai.rate_limit import RateLimiter
from app.ai.schemas import AIResponseSchema

AIProvider = BaseAIProvider


class OpenAICompatibleProvider:
    """Adapter for providers exposing the OpenAI chat-completions contract."""

    name = "openai-compatible"

    def __init__(
        self,
        api_key: SecretStr,
        model: str,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("provider timeout must be positive")
        self._api_key = api_key
        self.model = model
        self._base_url = base_url
        self._timeout_seconds = timeout_seconds
        self._rate_limiter = rate_limiter

    def analyze(self, prompt: str) -> AIResponseSchema:
        """Call the compatible API and validate its JSON response."""
        if self._rate_limiter is not None:
            self._rate_limiter.acquire()
        try:
            import openai
        except ImportError as exc:
            raise RuntimeError("openai package is not installed") from exc
        client_kwargs: dict[str, Any] = {
            "api_key": self._api_key.get_secret_value(),
            "timeout": self._timeout_seconds,
            "max_retries": 0,
        }
        if self._base_url:
            client_kwargs["base_url"] = self._base_url
        client = openai.OpenAI(**client_kwargs)
        response = client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
        )
        content = response.choices[0].message.content
        if not content:
            raise ValueError(f"{self.name} returned an empty response")
        return AIResponseSchema.model_validate_json(content)


class ClaudeClient:
    """Lazy Anthropic adapter; credentials never enter the prompt."""

    name = "anthropic"

    def __init__(
        self,
        api_key: SecretStr,
        model: str,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._rate_limiter = rate_limiter

    def analyze(self, prompt: str) -> AIResponseSchema:
        """Call Claude and validate its JSON response."""
        if self._rate_limiter is not None:
            self._rate_limiter.acquire()
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError("anthropic package is not installed") from exc
        client = anthropic.Anthropic(api_key=self._api_key.get_secret_value())
        response = client.messages.create(
            model=self.model,
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        content = "".join(
            block.text for block in response.content if block.type == "text"
        )
        if not content.strip():
            raise ValueError("Anthropic returned no text response")
        return AIResponseSchema.model_validate_json(content)


class GPTClient(OpenAICompatibleProvider):
    """Lazy OpenAI adapter; credentials never enter the prompt."""

    name = "openai"


class GeminiClient:
    """Google Gemini REST adapter with validated JSON output."""

    name = "gemini"

    def __init__(
        self,
        api_key: SecretStr,
        model: str = "gemini-3.1-flash-lite",
        timeout_seconds: float = 30.0,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Gemini timeout must be positive")
        self._api_key = api_key
        self.model = model
        self._timeout_seconds = timeout_seconds
        self._rate_limiter = rate_limiter

    def analyze(self, prompt: str) -> AIResponseSchema:
        """Call Gemini and validate its structured JSON response."""
        if self._rate_limiter is not None:
            self._rate_limiter.acquire()
        schema = AIResponseSchema.model_json_schema()
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        request = Request(
            (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent"
            ),
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key.get_secret_value(),
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"Gemini request failed (HTTP {exc.code})") from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError("Gemini request failed") from exc
        except json.JSONDecodeError as exc:
            raise ValueError("Gemini returned invalid JSON") from exc

        try:
            content = body["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Gemini returned no candidate content") from exc
        if not isinstance(content, str) or not content:
            raise ValueError("Gemini returned an empty response")
        return AIResponseSchema.model_validate_json(content)
