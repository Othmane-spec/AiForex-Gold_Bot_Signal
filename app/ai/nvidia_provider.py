"""NVIDIA NIM OpenAI-compatible provider adapter."""

from pydantic import SecretStr

from app.ai.providers import OpenAICompatibleProvider


class NvidiaProvider(OpenAICompatibleProvider):
    """Call an NVIDIA NIM model through its OpenAI-compatible API."""

    name = "nvidia"

    def __init__(
        self,
        api_key: SecretStr,
        model: str,
        base_url: str = "https://integrate.api.nvidia.com/v1",
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
        )

