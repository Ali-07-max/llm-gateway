"""Asynchronous Redis connection management."""

from redis.asyncio import Redis

from llm_gateway.core.config import Settings, get_settings


def create_redis_client(
    settings: Settings | None = None,
) -> Redis:
    """Create a configured asynchronous Redis client."""

    settings = settings or get_settings()

    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        encoding="utf-8",
        decode_responses=True,
        max_connections=settings.redis_max_connections,
        socket_connect_timeout=settings.redis_socket_connect_timeout,
        socket_timeout=settings.redis_socket_timeout,
        health_check_interval=30,
    )
