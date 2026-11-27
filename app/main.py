"""FastAPI application entry point."""

from collections.abc import Awaitable, Callable
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, Histogram, generate_latest

from app.api.dashboard import router as dashboard_router
from app.config import get_settings
from app.logging_config import configure_logging
from app.monitoring.health import DatabaseReadinessCheck, ReadinessChecker

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path", "status_code"],
)


def create_app() -> FastAPI:
    """Create the configured FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_file)
    application = FastAPI(title=settings.app_name)
    application.include_router(dashboard_router)
    readiness_checker = ReadinessChecker(
        {"database": DatabaseReadinessCheck(settings.database_url)}
    )

    @application.middleware("http")
    async def record_request_latency(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Measure request duration and expose it via header and Prometheus."""
        start = perf_counter()
        response = await call_next(request)
        elapsed_seconds = max(0.0, perf_counter() - start)
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            path=route_path,
            status_code=str(response.status_code),
        ).observe(elapsed_seconds)
        response.headers["X-Process-Time-Ms"] = f"{elapsed_seconds * 1000:.2f}"
        return response

    @application.get("/health", tags=["operations"])
    def health() -> dict[str, str]:
        """Return a non-sensitive liveness response."""
        return {"status": "ok", "environment": settings.environment}

    @application.get("/ready", tags=["operations"])
    def ready() -> Response:
        """Report whether required runtime dependencies are available."""
        report = readiness_checker.check()
        if not report.ready:
            return Response(
                content='{"status":"not_ready"}',
                status_code=503,
                media_type="application/json",
            )
        return Response(
            content='{"status":"ready"}',
            status_code=200,
            media_type="application/json",
        )

    @application.get("/metrics", tags=["operations"])
    def metrics() -> Response:
        """Expose Prometheus metrics without application secrets."""
        return Response(
            content=generate_latest(),
            media_type=CONTENT_TYPE_LATEST,
        )

    return application


app = create_app()
