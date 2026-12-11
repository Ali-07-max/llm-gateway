from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from llm_gateway.api.exception_handlers import register_exception_handlers
from llm_gateway.api.middleware import RequestContextMiddleware
from llm_gateway.api.router import api_router
from llm_gateway.core.config import get_settings
from llm_gateway.core.logging import configure_logging
from llm_gateway.infrastructure.redis import create_redis_client
from llm_gateway.observability.metrics import GatewayMetrics
from llm_gateway.observability.metrics import metrics as default_metrics
from llm_gateway.providers import create_default_registry


def create_app(
    gateway_metrics: GatewayMetrics | None = None,
) -> FastAPI:
    """Create and configure the LLM Gateway application."""

    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Manage shared application infrastructure."""

        redis_client = create_redis_client(settings)

        try:
            await redis_client.ping()
            app.state.redis = redis_client
            yield
        finally:
            await redis_client.aclose()
            app.state.redis = None

    # Configure structured JSON application logging.
    configure_logging()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=("A self-hosted LLM Gateway with intelligent fallback routing."),
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
        lifespan=lifespan,
    )

    # Initialize observability services.
    app.state.metrics = gateway_metrics or default_metrics

    # Register request correlation and HTTP instrumentation.
    app.add_middleware(
        RequestContextMiddleware,
        gateway_metrics=app.state.metrics,
    )

    # Initialize shared application services.
    app.state.provider_registry = create_default_registry()

    # Register standardized exception handlers.
    register_exception_handlers(app)

    app.include_router(api_router)

    @app.get("/", tags=["Root"])
    async def root() -> dict[str, str]:
        return {
            "name": settings.app_name,
            "status": "running",
        }

    return app


app = create_app()
