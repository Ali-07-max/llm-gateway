"""Integration tests for the Redis-backed circuit breaker."""

import asyncio
from uuid import uuid4

import pytest_asyncio

from llm_gateway.core.config import get_settings
from llm_gateway.infrastructure.circuit_breaker import (
    CircuitBreakerManager,
)
from llm_gateway.infrastructure.redis import create_redis_client


@pytest_asyncio.fixture
async def circuit_breaker():
    """Provide an isolated circuit breaker for each test."""

    redis_client = create_redis_client()

    settings = get_settings().model_copy(
        update={
            "circuit_breaker_failure_threshold": 2,
            "circuit_breaker_cooldown_seconds": 0.1,
        }
    )

    manager = CircuitBreakerManager(redis_client, settings)
    provider_key = f"test-{uuid4().hex}"

    try:
        await redis_client.ping()

        yield manager, provider_key

    finally:
        try:
            keys = manager._keys(provider_key)
            await redis_client.delete(*keys)
        finally:
            await redis_client.aclose()


async def open_circuit(manager, provider_key):
    """Generate enough failures to open a circuit."""

    transition = None

    for _ in range(manager.failure_threshold):
        permission = await manager.allow_request(provider_key)

        assert permission.allowed

        transition = await manager.record_failure(
            provider_key,
            permission,
        )

    return transition


async def test_circuit_transitions_through_all_states(circuit_breaker):
    """Verify CLOSED -> OPEN -> HALF_OPEN -> CLOSED."""

    manager, provider_key = circuit_breaker

    # Initially, the provider should be available.
    permission = await manager.allow_request(provider_key)

    assert permission.allowed is True
    assert permission.state == "closed"

    # Two consecutive failures should open the circuit.
    transition = await open_circuit(manager, provider_key)

    assert transition is not None
    assert transition.previous_state == "closed"
    assert transition.current_state == "open"
    assert transition.failure_count == 2
    assert "circuit_opened" in transition.event_types

    # Requests must be blocked while the circuit is open.
    blocked = await manager.allow_request(provider_key)

    assert blocked.allowed is False
    assert blocked.state == "open"

    # Wait for cooldown to expire.
    await asyncio.sleep(0.15)

    # One recovery probe should be permitted.
    probe = await manager.allow_request(provider_key)

    assert probe.allowed is True
    assert probe.state == "half_open"
    assert probe.probe_token is not None

    # Successful recovery closes the circuit.
    transition = await manager.record_success(
        provider_key,
        probe,
    )

    assert transition is not None
    assert transition.previous_state == "half_open"
    assert transition.current_state == "closed"
    assert "recovery_succeeded" in transition.event_types
    assert "circuit_closed" in transition.event_types

    # Normal requests are allowed again.
    recovered = await manager.allow_request(provider_key)

    assert recovered.allowed is True
    assert recovered.state == "closed"


async def test_only_one_concurrent_half_open_probe_is_allowed(
    circuit_breaker,
):
    """Verify atomic probe acquisition under concurrent requests."""

    manager, provider_key = circuit_breaker

    await open_circuit(manager, provider_key)

    await asyncio.sleep(0.15)

    # Simulate 16 requests reaching the recovering provider together.
    permissions = await asyncio.gather(
        *[manager.allow_request(provider_key) for _ in range(16)]
    )

    allowed_probes = [permission for permission in permissions if permission.allowed]

    # Exactly one request must acquire the recovery probe.
    assert len(allowed_probes) == 1

    probe = allowed_probes[0]

    assert probe.state == "half_open"
    assert probe.probe_token is not None

    transition = await manager.record_success(
        provider_key,
        probe,
    )

    assert transition is not None
    assert transition.current_state == "closed"


async def test_failed_half_open_probe_reopens_circuit(circuit_breaker):
    """Verify that a failed recovery probe opens the circuit again."""

    manager, provider_key = circuit_breaker

    await open_circuit(manager, provider_key)

    await asyncio.sleep(0.15)

    probe = await manager.allow_request(provider_key)

    assert probe.allowed
    assert probe.state == "half_open"

    transition = await manager.record_failure(
        provider_key,
        probe,
    )

    assert transition is not None
    assert transition.previous_state == "half_open"
    assert transition.current_state == "open"
    assert "circuit_opened" in transition.event_types

    blocked = await manager.allow_request(provider_key)

    assert blocked.allowed is False
    assert blocked.state == "open"


async def test_expired_probe_lease_rejects_stale_result(circuit_breaker):
    """Ensure an expired probe cannot overwrite a newer probe result."""

    manager, provider_key = circuit_breaker

    await open_circuit(manager, provider_key)

    await asyncio.sleep(0.15)

    # First worker obtains a short lease.
    first_probe = await manager.allow_request(
        provider_key,
        probe_lease_ms=40,
    )

    assert first_probe.allowed
    assert first_probe.probe_token is not None

    # Its lease expires.
    await asyncio.sleep(0.06)

    # A different worker acquires the new lease.
    second_probe = await manager.allow_request(
        provider_key,
        probe_lease_ms=1000,
    )

    assert second_probe.allowed
    assert second_probe.probe_token != first_probe.probe_token

    # The stale worker must not be able to close the circuit.
    stale_transition = await manager.record_success(
        provider_key,
        first_probe,
    )

    assert stale_transition is None

    # The current probe owner can successfully close it.
    transition = await manager.record_success(
        provider_key,
        second_probe,
    )

    assert transition is not None
    assert transition.current_state == "closed"


async def test_abandoned_probe_can_be_reacquired(circuit_breaker):
    """Verify that an abandoned probe doesn't block recovery."""
    manager, provider_key = circuit_breaker

    await open_circuit(manager, provider_key)
    await asyncio.sleep(0.15)

    first_probe = await manager.allow_request(provider_key)

    assert first_probe.allowed
    assert first_probe.state == "half_open"

    released = await manager.release_probe(
        provider_key,
        first_probe,
    )

    assert released is True

    second_probe = await manager.allow_request(provider_key)

    assert second_probe.allowed
    assert second_probe.state == "half_open"
    assert second_probe.probe_token != first_probe.probe_token

    transition = await manager.record_success(
        provider_key,
        second_probe,
    )

    assert transition is not None
    assert transition.current_state == "closed"
