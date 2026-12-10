"""Dependencies for resolving application-level provider services."""

from fastapi import HTTPException, Request, status

from llm_gateway.providers import ProviderRegistry


def get_provider_registry(request: Request) -> ProviderRegistry:
    """Retrieve the registry initialized by the application factory."""

    registry = getattr(
        request.app.state,
        "provider_registry",
        None,
    )

    if not isinstance(registry, ProviderRegistry):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Provider registry is not initialized.",
        )

    return registry
