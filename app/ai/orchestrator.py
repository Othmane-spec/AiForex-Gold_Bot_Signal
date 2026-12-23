"""Bounded, parallel orchestration of independent AI providers."""

from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from time import monotonic, sleep

from app.ai.audit_service import AIAuditService
from app.ai.base_provider import BaseAIProvider
from app.ai.fallback_manager import FallbackManager
from app.ai.prompt_manager import PromptManager
from app.ai.response_validator import ResponseValidator
from app.ai.schemas import AIResponseSchema, MarketContext
from app.logging_config import redact_secrets
from app.monitoring.metrics import TradingMetrics


@dataclass(frozen=True, slots=True)
class ProviderResult:
    """Validated response or explicit provider failure."""

    provider: str
    model: str
    response: AIResponseSchema | None
    error: str | None


@dataclass(frozen=True, slots=True)
class OrchestrationResult:
    """Both provider results from one equivalent market context."""

    prompt: str
    providers: tuple[ProviderResult, ...]

    @property
    def can_proceed(self) -> bool:
        """Return whether both independent providers produced valid output."""
        return all(item.response is not None for item in self.providers)


class AIOrchestrator:
    """Call providers with bounded retries and fail-closed errors."""

    def __init__(
        self,
        providers: tuple[BaseAIProvider, ...],
        prompt_manager: PromptManager | None = None,
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        retry_delay_seconds: float = 0.25,
        response_validator: ResponseValidator | None = None,
        audit_service: AIAuditService | None = None,
        fallback_manager: FallbackManager | None = None,
        metrics: TradingMetrics | None = None,
    ) -> None:
        if not providers:
            raise ValueError("at least one AI provider is required")
        if timeout_seconds <= 0 or max_retries < 0 or retry_delay_seconds < 0:
            raise ValueError("invalid timeout, retry, or backoff settings")
        self._providers = providers
        self._prompt_manager = prompt_manager or PromptManager()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._retry_delay_seconds = retry_delay_seconds
        self._response_validator = response_validator or ResponseValidator()
        self._audit_service = audit_service
        self._fallback_manager = fallback_manager
        self._metrics = metrics

    def analyze(self, context: MarketContext) -> OrchestrationResult:
        """Analyze one context with all providers using the same prompt."""
        if self._fallback_manager is not None:
            self._fallback_manager.reset_turn()
        prompt = self._prompt_manager.build(context)
        executor = ThreadPoolExecutor(max_workers=len(self._providers))
        tasks = [
            (provider, executor.submit(self._call_provider, provider, prompt))
            for provider in self._providers
        ]
        results: list[ProviderResult] = []
        try:
            for provider, future in tasks:
                results.append(self._resolve(provider, future, prompt))
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return OrchestrationResult(prompt=prompt, providers=tuple(results))

    def _call_provider(self, provider: BaseAIProvider, prompt: str) -> AIResponseSchema:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            started = monotonic()
            try:
                response = provider.analyze(prompt)
                if self._metrics is not None:
                    self._metrics.ai_provider_latency_seconds.labels(
                        provider=provider.name,
                        model=provider.model,
                    ).observe(monotonic() - started)
                return response
            except Exception as exc:
                last_error = exc
                if self._metrics is not None:
                    self._metrics.ai_provider_latency_seconds.labels(
                        provider=provider.name,
                        model=provider.model,
                    ).observe(monotonic() - started)
                if attempt < self._max_retries and self._retry_delay_seconds:
                    sleep(self._retry_delay_seconds * (2**attempt))
        assert last_error is not None
        raise last_error

    def _resolve(
        self,
        provider: BaseAIProvider,
        future: Future[AIResponseSchema],
        prompt: str,
    ) -> ProviderResult:
        try:
            response = self._response_validator.validate(
                future.result(self._timeout_seconds)
            )
            return self._success(provider, response)
        except TimeoutError:
            future.cancel()
            error = "provider timeout"
        except Exception as exc:
            error = redact_secrets(str(exc))

        self._audit_failure(provider, error)
        if self._fallback_manager:
            fallback = self._fallback_manager.resolve(provider, primary_failed=True)
            if fallback is not None:
                fb_executor = ThreadPoolExecutor(max_workers=1)
                fb_future = fb_executor.submit(self._call_provider, fallback, prompt)
                try:
                    response = self._response_validator.validate(
                        fb_future.result(self._timeout_seconds)
                    )
                    return self._success(fallback, response)
                except TimeoutError:
                    fb_future.cancel()
                    self._audit_failure(fallback, "provider timeout")
                    error = f"{error}; fallback failed: provider timeout"
                except Exception as exc:
                    cleaned = redact_secrets(str(exc))
                    self._audit_failure(fallback, cleaned)
                    error = f"{error}; fallback failed: {cleaned}"
                finally:
                    fb_executor.shutdown(wait=False, cancel_futures=True)
        return ProviderResult(provider.name, provider.model, None, error)

    def _success(
        self, provider: BaseAIProvider, response: AIResponseSchema
    ) -> ProviderResult:
        if self._audit_service:
            self._audit_service.record(
                provider.name,
                provider.model,
                self._prompt_manager.version,
                success=True,
            )
        return ProviderResult(provider.name, provider.model, response, None)

    def _audit_failure(self, provider: BaseAIProvider, error: str) -> None:
        if self._metrics is not None:
            self._metrics.provider_failures.labels(provider=provider.name).inc()
        if self._audit_service:
            self._audit_service.record(
                provider.name,
                provider.model,
                self._prompt_manager.version,
                success=False,
                error=error,
            )
