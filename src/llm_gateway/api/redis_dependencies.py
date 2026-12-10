"""Dependencies for accessing shared application infrastructure."""

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis


def get_redis_client(request: Request) -> Redis:
    """Retrieve the Redis client initialized during application startup."""

    redis_client = getattr(
        request.app.state,
        "redis",
        None,
    )

    if not isinstance(redis_client, Redis):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Redis connection is not initialized.",
        )

    return redis_client
