from fastapi import FastAPI

from llm_gateway.api.router import api_router
from llm_gateway.core.config import get_settings


def create_app() -> FastAPI:
    """
    Application factory.

    Creates and configures the FastAPI application.
    """

    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=("A self-hosted LLM Gateway with intelligent fallback routing."),
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
    )

    app.include_router(api_router)

    @app.get("/", tags=["Root"])
    async def root() -> dict[str, str]:
        return {
            "name": settings.app_name,
            "status": "running",
        }

    return app


app = create_app()
