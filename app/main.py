"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.dashboard import router as dashboard_router
from app.config import get_settings
from app.logging_config import configure_logging
from app.monitoring.health import DatabaseReadinessCheck, ReadinessChecker


def create_app() -> FastAPI:
    """Create the configured FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_file)
    application = FastAPI(title=settings.app_name)
    application.include_router(dashboard_router)
    readiness_checker = ReadinessChecker(
        {"database": DatabaseReadinessCheck(settings.database_url)}
    )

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
