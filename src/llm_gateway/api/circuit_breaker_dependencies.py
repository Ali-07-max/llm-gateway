"""Dependencies for provider circuit-breaker management."""

from typing import Annotated

from fastapi import Depends
from redis.asyncio import Redis

from llm_gateway.api.redis_dependencies import get_redis_client
from llm_gateway.infrastructure.circuit_breaker import CircuitBreakerManager


def get_circuit_breaker_manager(
    redis_client: Annotated[
        Redis,
        Depends(get_redis_client),
    ],
) -> CircuitBreakerManager:
    """Create a manager using the application's shared Redis client."""

    return CircuitBreakerManager(redis_client)
