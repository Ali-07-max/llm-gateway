"""Atomic Redis-backed provider circuit-breaker management."""

import logging
from dataclasses import dataclass
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from llm_gateway.core.config import Settings, get_settings

logger = logging.getLogger("llm_gateway.circuit_breaker")

RELEASE_PROBE_SCRIPT = """
local lock_token = redis.call('GET', KEYS[2])

if ARGV[1] == '' or lock_token ~= ARGV[1] then
    return 0
end

local state = redis.call('HGET', KEYS[1], 'state')

if state ~= 'half_open' then
    return 0
end

redis.call('DEL', KEYS[2])

return 1
"""
ALLOW_REQUEST_SCRIPT = """
local state = redis.call('HGET', KEYS[1], 'state')

if not state then
    redis.call('HSET', KEYS[1], 'state', 'closed', 'failures', 0)
    state = 'closed'
end

if state == 'closed' then
    return {1, 'closed', 0, ''}
end

local time = redis.call('TIME')
local now_ms = tonumber(time[1]) * 1000
    + math.floor(tonumber(time[2]) / 1000)

if state == 'open' then
    local open_until = tonumber(
        redis.call('HGET', KEYS[1], 'open_until_ms')
    ) or 0

    if now_ms < open_until then
        return {0, 'open', open_until - now_ms, ''}
    end

    state = 'half_open'
end

if state == 'half_open' then
    local acquired = redis.call(
        'SET',
        KEYS[2],
        ARGV[1],
        'NX',
        'PX',
        ARGV[2]
    )

    if acquired then
        redis.call('HSET', KEYS[1], 'state', 'half_open')
        return {1, 'half_open', 0, ARGV[1]}
    end

    return {0, 'half_open', 0, ''}
end

return {0, state, 0, ''}
"""

RELEASE_PROBE_SCRIPT = """
local lock_token = redis.call('GET', KEYS[2])

if ARGV[1] == '' or lock_token ~= ARGV[1] then
    return 0
end

local state = redis.call('HGET', KEYS[1], 'state')

if state ~= 'half_open' then
    return 0
end

redis.call('DEL', KEYS[2])

return 1
"""
RECORD_FAILURE_SCRIPT = """
local state = redis.call('HGET', KEYS[1], 'state') or 'closed'
local failures = tonumber(
    redis.call('HGET', KEYS[1], 'failures')
) or 0

if state == 'half_open' then
    local lock_token = redis.call('GET', KEYS[2])

    if ARGV[1] == '' or lock_token ~= ARGV[1] then
        return {0, state, failures}
    end

    local threshold = tonumber(ARGV[2])

    if failures < threshold then
        failures = threshold
    end

    local time = redis.call('TIME')
    local now_ms = tonumber(time[1]) * 1000
        + math.floor(tonumber(time[2]) / 1000)

    local open_until = now_ms + tonumber(ARGV[3])

    redis.call(
        'HSET',
        KEYS[1],
        'state', 'open',
        'failures', failures,
        'open_until_ms', open_until
    )

    redis.call('DEL', KEYS[2])

    return {1, 'open', failures}
end

if state ~= 'closed' then
    return {0, state, failures}
end

failures = redis.call('HINCRBY', KEYS[1], 'failures', 1)

if failures >= tonumber(ARGV[2]) then
    local time = redis.call('TIME')
    local now_ms = tonumber(time[1]) * 1000
        + math.floor(tonumber(time[2]) / 1000)

    local open_until = now_ms + tonumber(ARGV[3])

    redis.call(
        'HSET',
        KEYS[1],
        'state', 'open',
        'open_until_ms', open_until
    )

    return {1, 'open', failures}
end

return {0, 'closed', failures}
"""


RECORD_SUCCESS_SCRIPT = """
local state = redis.call('HGET', KEYS[1], 'state') or 'closed'

if state == 'half_open' then
    local lock_token = redis.call('GET', KEYS[2])

    if ARGV[1] == '' or lock_token ~= ARGV[1] then
        return {0, state, 0}
    end

    redis.call(
        'HSET',
        KEYS[1],
        'state', 'closed',
        'failures', 0
    )

    redis.call('HDEL', KEYS[1], 'open_until_ms')
    redis.call('DEL', KEYS[2])

    return {1, 'closed', 0}
end

if state == 'closed' then
    redis.call('HSET', KEYS[1], 'failures', 0)
    return {0, 'closed', 0}
end

return {
    0,
    state,
    tonumber(redis.call('HGET', KEYS[1], 'failures')) or 0
}
"""


@dataclass(frozen=True, slots=True)
class CircuitPermission:
    """Permission to execute a provider request."""

    allowed: bool
    state: str
    retry_after_ms: int = 0
    probe_token: str | None = None
    redis_available: bool = True


@dataclass(frozen=True, slots=True)
class CircuitTransition:
    """A successfully recorded circuit-breaker state transition."""

    event_types: tuple[str, ...]
    previous_state: str
    current_state: str
    failure_count: int


class CircuitBreakerManager:
    """Manage provider circuit states using atomic Redis operations."""

    def __init__(
        self,
        redis_client: Redis,
        settings: Settings | None = None,
    ) -> None:
        settings = settings or get_settings()

        self.redis = redis_client
        self.failure_threshold = settings.circuit_breaker_failure_threshold
        self.cooldown_ms = int(settings.circuit_breaker_cooldown_seconds * 1000)

        async def release_probe(
            self,
            provider_key: str,
            permission: CircuitPermission,
        ) -> bool:
            """Release an abandoned half-open probe without changing state."""

            if (
                not permission.allowed
                or not permission.redis_available
                or permission.state != "half_open"
                or not permission.probe_token
            ):
                return False

            state_key, lock_key = self._keys(provider_key)

            try:
                result = await self.redis.eval(
                    RELEASE_PROBE_SCRIPT,
                    2,
                    state_key,
                    lock_key,
                    permission.probe_token,
                )

            except RedisError:
                logger.warning(
                    "Unable to release circuit-breaker probe",
                    extra={
                        "event": "circuit_breaker_redis_unavailable",
                        "provider": provider_key,
                        "error_code": "redis_unavailable",
                    },
                )
                return False

            return bool(int(result))

    async def release_probe(
        self,
        provider_key: str,
        permission: CircuitPermission,
    ) -> bool:
        """Release an abandoned half-open probe without changing state."""

        if (
            not permission.allowed
            or not permission.redis_available
            or permission.state != "half_open"
            or not permission.probe_token
        ):
            return False

        state_key, lock_key = self._keys(provider_key)

        try:
            result = await self.redis.eval(
                RELEASE_PROBE_SCRIPT,
                2,
                state_key,
                lock_key,
                permission.probe_token,
            )

        except RedisError:
            logger.warning(
                "Unable to release circuit-breaker probe",
                extra={
                    "event": "circuit_breaker_redis_unavailable",
                    "provider": provider_key,
                    "error_code": "redis_unavailable",
                },
            )
            return False

        return bool(int(result))

    @staticmethod
    def _keys(provider_key: str) -> tuple[str, str]:
        """Build Redis keys sharing the same cluster hash slot."""

        if not provider_key or provider_key != provider_key.strip():
            raise ValueError("Invalid provider key.")

        prefix = f"llm_gateway:circuit_breaker:{{{provider_key}}}"

        return (
            f"{prefix}:state",
            f"{prefix}:probe_lock",
        )

    async def allow_request(
        self,
        provider_key: str,
        *,
        probe_lease_ms: int = 60_000,
    ) -> CircuitPermission:
        """Atomically check whether a provider request is permitted."""

        state_key, lock_key = self._keys(provider_key)
        token = uuid4().hex
        lease_ms = max(1, probe_lease_ms)

        try:
            result = await self.redis.eval(
                ALLOW_REQUEST_SCRIPT,
                2,
                state_key,
                lock_key,
                token,
                lease_ms,
            )

        except RedisError:
            logger.warning(
                "Redis unavailable; allowing provider request",
                extra={
                    "event": "circuit_breaker_redis_unavailable",
                    "provider": provider_key,
                    "error_code": "redis_unavailable",
                },
            )

            return CircuitPermission(
                allowed=True,
                state="redis_unavailable",
                redis_available=False,
            )

        return CircuitPermission(
            allowed=bool(int(result[0])),
            state=str(result[1]),
            retry_after_ms=int(result[2]),
            probe_token=str(result[3]) or None,
        )

    async def record_failure(
        self,
        provider_key: str,
        permission: CircuitPermission,
    ) -> CircuitTransition | None:
        """Record a retryable provider failure."""

        if not permission.allowed or not permission.redis_available:
            return None

        state_key, lock_key = self._keys(provider_key)

        try:
            result = await self.redis.eval(
                RECORD_FAILURE_SCRIPT,
                2,
                state_key,
                lock_key,
                permission.probe_token or "",
                self.failure_threshold,
                self.cooldown_ms,
            )

        except RedisError:
            logger.warning(
                "Unable to record circuit-breaker failure",
                extra={
                    "event": "circuit_breaker_redis_unavailable",
                    "provider": provider_key,
                    "error_code": "redis_unavailable",
                },
            )
            return None

        changed = bool(int(result[0]))

        if not changed:
            return None

        return CircuitTransition(
            event_types=("circuit_opened",),
            previous_state=permission.state,
            current_state=str(result[1]),
            failure_count=int(result[2]),
        )

    async def record_success(
        self,
        provider_key: str,
        permission: CircuitPermission,
    ) -> CircuitTransition | None:
        """Record success and reset consecutive provider failures."""

        if not permission.allowed or not permission.redis_available:
            return None

        state_key, lock_key = self._keys(provider_key)

        try:
            result = await self.redis.eval(
                RECORD_SUCCESS_SCRIPT,
                2,
                state_key,
                lock_key,
                permission.probe_token or "",
            )

        except RedisError:
            logger.warning(
                "Unable to record circuit-breaker success",
                extra={
                    "event": "circuit_breaker_redis_unavailable",
                    "provider": provider_key,
                    "error_code": "redis_unavailable",
                },
            )
            return None

        changed = bool(int(result[0]))

        if not changed:
            return None

        return CircuitTransition(
            event_types=(
                "recovery_succeeded",
                "circuit_closed",
            ),
            previous_state=permission.state,
            current_state=str(result[1]),
            failure_count=int(result[2]),
        )
