from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from redis.asyncio import Redis
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from llm_gateway.core.config import get_settings
from llm_gateway.core.security import generate_api_key
from llm_gateway.db.models import (
    APIKey,
    GatewayModel,
    GatewayRequest,
    Provider,
    ProviderHealthEvent,
    ProviderModel,
    RequestAttempt,
    RoutingPolicy,
    RoutingPolicyTarget,
    UsageRecord,
    User,
)
from llm_gateway.db.seed import seed_database
from llm_gateway.db.session import SessionFactory, engine
from llm_gateway.infrastructure.circuit_breaker import (
    CircuitBreakerManager,
)
from llm_gateway.infrastructure.redis import create_redis_client
from llm_gateway.providers import (
    MockProvider,
    ProviderRegistry,
)
from llm_gateway.providers.base import (
    ProviderError,
    ProviderRequest,
    ProviderResult,
)
from llm_gateway.schemas.chat import ChatCompletionRequest
from llm_gateway.services.chat_completion import (
    ChatCompletionService,
    GatewayModelNotFoundError,
    NoAvailableProviderError,
    ProviderExecutionFailedError,
    ProviderHintNotAllowedError,
    StreamingNotSupportedError,
)

TEST_PEPPER = "service-test-pepper-0123456789abcdef"


@dataclass
class ServiceContext:
    session: AsyncSession
    user_id: UUID
    api_key_id: UUID


@pytest_asyncio.fixture
async def service_context():
    """Prepare the catalog and an authenticated test identity."""

    await engine.dispose()
    await seed_database()

    suffix = uuid4().hex

    async with SessionFactory() as setup_session:
        async with setup_session.begin():
            user = User(
                email=f"service-{suffix}@example.test",
                full_name="Service Integration User",
                password_hash="test-only-password-hash",
                is_active=True,
            )
            setup_session.add(user)
            await setup_session.flush()

            generated = generate_api_key(TEST_PEPPER)

            api_key = APIKey(
                user_id=user.id,
                team_id=None,
                name="Service Integration Key",
                key_prefix=generated.key_prefix,
                key_hash=generated.key_hash,
            )
            setup_session.add(api_key)
            await setup_session.flush()

            user_id = user.id
            api_key_id = api_key.id

    session = SessionFactory()

    context = ServiceContext(
        session=session,
        user_id=user_id,
        api_key_id=api_key_id,
    )

    try:
        yield context

    finally:
        await session.close()

        # Delete request history before its parent API key and user.
        async with SessionFactory() as cleanup:
            async with cleanup.begin():
                request_ids = select(GatewayRequest.id).where(
                    GatewayRequest.user_id == user_id
                )

                attempt_ids = select(RequestAttempt.id).where(
                    RequestAttempt.request_id.in_(request_ids)
                )

                await cleanup.execute(
                    delete(UsageRecord).where(
                        UsageRecord.request_attempt_id.in_(attempt_ids)
                    )
                )

                await cleanup.execute(
                    delete(RequestAttempt).where(
                        RequestAttempt.request_id.in_(request_ids)
                    )
                )

                await cleanup.execute(
                    delete(GatewayRequest).where(GatewayRequest.user_id == user_id)
                )

                await cleanup.execute(delete(APIKey).where(APIKey.id == api_key_id))

                await cleanup.execute(delete(User).where(User.id == user_id))

        await engine.dispose()


@pytest_asyncio.fixture
async def fallback_catalog(service_context):
    """Create isolated two-provider routing configuration."""

    suffix = uuid4().hex
    alias = f"fallback-{suffix[:12]}"
    secondary_key = f"mock_secondary_{suffix[:8]}"

    async with service_context.session.begin():
        session = service_context.session

        primary_provider = await session.scalar(
            select(Provider).where(Provider.provider_key == "mock")
        )
        assert primary_provider is not None

        primary_model = await session.scalar(
            select(ProviderModel).where(
                ProviderModel.provider_id == primary_provider.id,
                ProviderModel.provider_model_name == "mock-chat-v1",
            )
        )
        assert primary_model is not None

        policy = RoutingPolicy(
            name=f"fallback-test-{suffix}",
            description="Isolated integration-test fallback policy.",
            max_attempts=2,
            provider_timeout_ms=5000,
            total_timeout_ms=15000,
            is_enabled=True,
        )

        secondary_provider = Provider(
            provider_key=secondary_key,
            display_name="Secondary Mock Provider",
            is_enabled=True,
        )

        session.add_all([policy, secondary_provider])
        await session.flush()

        secondary_model = ProviderModel(
            provider_id=secondary_provider.id,
            provider_model_name="mock-secondary-v1",
            display_name="Secondary Mock Model",
            context_window=8192,
            max_output_tokens=1024,
            supports_streaming=False,
            supports_tools=False,
            supports_vision=False,
            is_enabled=True,
        )

        session.add(secondary_model)
        await session.flush()

        gateway_model = GatewayModel(
            alias=alias,
            display_name="Fallback Integration Test",
            description="Temporary model for fallback testing.",
            routing_policy_id=policy.id,
            is_enabled=True,
        )

        session.add(gateway_model)
        await session.flush()

        session.add_all(
            [
                RoutingPolicyTarget(
                    routing_policy_id=policy.id,
                    provider_id=primary_provider.id,
                    model_id=primary_model.id,
                    priority=1,
                    is_enabled=True,
                ),
                RoutingPolicyTarget(
                    routing_policy_id=policy.id,
                    provider_id=secondary_provider.id,
                    model_id=secondary_model.id,
                    priority=2,
                    is_enabled=True,
                ),
            ]
        )

        await session.flush()

        catalog = {
            "alias": alias,
            "secondary_key": secondary_key,
            "primary_provider_id": primary_provider.id,
            "policy_id": policy.id,
            "gateway_model_id": gateway_model.id,
            "secondary_provider_id": secondary_provider.id,
            "secondary_model_id": secondary_model.id,
        }

    yield catalog

    # Remove request history before deleting its referenced catalog records.
    async with SessionFactory() as cleanup:
        async with cleanup.begin():
            trace_values = (
                await cleanup.scalars(
                    select(GatewayRequest.trace_id).where(
                        GatewayRequest.user_id == service_context.user_id
                    )
                )
            ).all()

            correlated_request_ids = [f"req_{trace_id}" for trace_id in trace_values]

            if correlated_request_ids:
                await cleanup.execute(
                    delete(ProviderHealthEvent).where(
                        ProviderHealthEvent.details["request_id"].astext.in_(
                            correlated_request_ids
                        )
                    )
                )
            request_ids = select(GatewayRequest.id).where(
                GatewayRequest.user_id == service_context.user_id
            )

            attempt_ids = select(RequestAttempt.id).where(
                RequestAttempt.request_id.in_(request_ids)
            )

            await cleanup.execute(
                delete(UsageRecord).where(
                    UsageRecord.request_attempt_id.in_(attempt_ids)
                )
            )
            await cleanup.execute(
                delete(RequestAttempt).where(RequestAttempt.request_id.in_(request_ids))
            )
            await cleanup.execute(
                delete(GatewayRequest).where(
                    GatewayRequest.user_id == service_context.user_id
                )
            )

            await cleanup.execute(
                delete(GatewayModel).where(
                    GatewayModel.id == catalog["gateway_model_id"]
                )
            )
            await cleanup.execute(
                delete(RoutingPolicyTarget).where(
                    RoutingPolicyTarget.routing_policy_id == catalog["policy_id"]
                )
            )
            await cleanup.execute(
                delete(RoutingPolicy).where(RoutingPolicy.id == catalog["policy_id"])
            )
            await cleanup.execute(
                delete(ProviderModel).where(
                    ProviderModel.id == catalog["secondary_model_id"]
                )
            )
            await cleanup.execute(
                delete(Provider).where(Provider.id == catalog["secondary_provider_id"])
            )


@pytest.fixture
def registry():
    registry = ProviderRegistry()
    registry.register(MockProvider())
    return registry


class NamedMockProvider(MockProvider):
    """Mock adapter with a configurable provider identity."""

    def __init__(self, provider_key: str, failure_mode="none"):
        super().__init__(failure_mode=failure_mode)
        self.provider_key = provider_key


class NonRetryableMockProvider(NamedMockProvider):
    """Mock provider that always returns a non-retryable error."""

    async def complete(
        self,
        request: ProviderRequest,
    ) -> ProviderResult:
        raise ProviderError(
            "Simulated permanent provider failure.",
            code="mock_permanent_error",
            retryable=False,
            status_code=400,
        )


def make_request(**overrides):
    values = {
        "model": "smart-chat",
        "messages": [
            {
                "role": "user",
                "content": "Explain an LLM gateway.",
            }
        ],
    }
    values.update(overrides)
    return ChatCompletionRequest(**values)


def build_service(context, registry, circuit_breaker=None):
    return ChatCompletionService(
        context.session,
        registry,
        circuit_breaker=circuit_breaker,
    )


async def execute_service(
    context,
    registry,
    request,
    *,
    trace_id=None,
    circuit_breaker=None,
):
    return await build_service(
        context,
        registry,
        circuit_breaker,
    ).complete(
        request,
        user_id=context.user_id,
        api_key_id=context.api_key_id,
        team_id=None,
        trace_id=trace_id if trace_id is not None else uuid4().hex,
    )


@pytest_asyncio.fixture
async def routing_circuit_breaker(fallback_catalog):
    """Create an isolated circuit breaker for routing integration tests."""

    redis_client = create_redis_client()

    settings = get_settings().model_copy(
        update={
            "circuit_breaker_failure_threshold": 1,
            "circuit_breaker_cooldown_seconds": 30.0,
        }
    )

    manager = CircuitBreakerManager(redis_client, settings)

    redis_keys = [
        *manager._keys("mock"),
        *manager._keys(fallback_catalog["secondary_key"]),
    ]

    try:
        await redis_client.ping()

        # Ensure the shared primary mock starts in a clean state.
        await redis_client.delete(*redis_keys)

        yield manager

    finally:
        await redis_client.delete(*redis_keys)
        await redis_client.aclose()


@pytest.mark.asyncio
async def test_service_completes_chat_request(
    service_context,
    registry,
):
    trace_id = uuid4().hex

    response = await execute_service(
        service_context,
        registry,
        make_request(),
        trace_id=trace_id,
    )

    assert response.object == "chat.completion"
    assert response.model == "smart-chat"
    assert response.choices[0].message.role == "assistant"
    assert response.choices[0].message.content == (
        "Mock response to: Explain an LLM gateway."
    )

    assert response.gateway.provider == "mock"
    assert response.gateway.actual_model == "mock-chat-v1"
    assert response.gateway.fallback_used is False
    assert response.gateway.attempt_count == 1
    assert response.gateway.usage_estimated is True

    # Verify the persisted gateway request.
    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.user_id == service_context.user_id)
    )

    assert request_record is not None
    assert request_record.status == "succeeded"
    assert request_record.requested_model == "smart-chat"
    assert request_record.trace_id == trace_id
    assert response.gateway.request_id == f"req_{trace_id}"
    assert request_record.duration_ms is not None
    assert request_record.completed_at is not None

    # Verify the persisted provider attempt.
    attempt = await service_context.session.scalar(
        select(RequestAttempt).where(RequestAttempt.request_id == request_record.id)
    )

    assert attempt is not None
    assert attempt.status == "succeeded"
    assert attempt.attempt_number == 1
    assert attempt.is_fallback is False
    assert attempt.http_status_code == 200
    assert attempt.latency_ms is not None

    # Verify usage information and unknown monetary cost.
    usage = await service_context.session.scalar(
        select(UsageRecord).where(UsageRecord.request_attempt_id == attempt.id)
    )

    assert usage is not None
    assert usage.input_tokens == response.usage.prompt_tokens
    assert usage.output_tokens == response.usage.completion_tokens
    assert usage.usage_source == "gateway_estimated"
    assert usage.input_cost is None
    assert usage.output_cost is None
    assert usage.total_cost is None


@pytest.mark.asyncio
async def test_service_rejects_unknown_gateway_model(
    service_context,
    registry,
):
    with pytest.raises(GatewayModelNotFoundError):
        await execute_service(
            service_context,
            registry,
            make_request(model="unknown-model"),
        )

    assert (
        await service_context.session.scalar(
            select(func.count()).select_from(GatewayRequest)
        )
        == 0
    )


@pytest.mark.asyncio
async def test_service_rejects_unapproved_provider_hint(
    service_context,
    registry,
):
    with pytest.raises(ProviderHintNotAllowedError):
        await execute_service(
            service_context,
            registry,
            make_request(provider="openai"),
        )

    rejected_request = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.user_id == service_context.user_id)
    )

    assert rejected_request is not None
    assert rejected_request.status == "rejected"
    assert rejected_request.error_code == "provider_not_allowed"


@pytest.mark.asyncio
async def test_service_rejects_streaming_until_implemented(
    service_context,
    registry,
):
    with pytest.raises(StreamingNotSupportedError):
        await execute_service(
            service_context,
            registry,
            make_request(stream=True),
        )

    assert (
        await service_context.session.scalar(
            select(func.count()).select_from(GatewayRequest)
        )
        == 0
    )


@pytest.mark.asyncio
async def test_service_reports_and_persists_provider_failure(
    service_context,
):
    failing_registry = ProviderRegistry()
    failing_registry.register(MockProvider(failure_mode="retryable"))

    with pytest.raises(ProviderExecutionFailedError) as error:
        await execute_service(
            service_context,
            failing_registry,
            make_request(),
        )

    assert error.value.code == "mock_transient_error"

    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.user_id == service_context.user_id)
    )

    assert request_record is not None
    assert request_record.status == "failed"
    assert request_record.error_code == "mock_transient_error"

    attempt = await service_context.session.scalar(
        select(RequestAttempt).where(RequestAttempt.request_id == request_record.id)
    )

    assert attempt is not None
    assert attempt.status == "failed"
    assert attempt.error_code == "mock_transient_error"
    assert attempt.http_status_code == 503
    assert attempt.completed_at is not None

    # Failed attempts must not have successful usage records.
    assert (
        await service_context.session.scalar(
            select(func.count()).select_from(UsageRecord)
        )
        == 0
    )


@pytest.mark.asyncio
async def test_service_persists_provider_timeout(
    service_context,
):
    timeout_registry = ProviderRegistry()
    timeout_registry.register(MockProvider(failure_mode="timeout"))

    with pytest.raises(ProviderExecutionFailedError) as error:
        await execute_service(
            service_context,
            timeout_registry,
            make_request(),
        )

    assert error.value.code == "provider_timeout"

    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.user_id == service_context.user_id)
    )

    assert request_record is not None
    assert request_record.status == "timed_out"

    attempt = await service_context.session.scalar(
        select(RequestAttempt).where(RequestAttempt.request_id == request_record.id)
    )

    assert attempt is not None
    assert attempt.status == "timed_out"
    assert attempt.http_status_code == 504


@pytest.mark.asyncio
async def test_service_rejects_disabled_routing_policy(
    service_context,
    registry,
):
    gateway_model = await service_context.session.scalar(
        select(GatewayModel).where(GatewayModel.alias == "smart-chat")
    )

    assert gateway_model is not None

    policy = await service_context.session.scalar(
        select(RoutingPolicy).where(RoutingPolicy.id == gateway_model.routing_policy_id)
    )

    assert policy is not None

    policy.is_enabled = False
    await service_context.session.commit()

    with pytest.raises(NoAvailableProviderError):
        await execute_service(
            service_context,
            registry,
            make_request(),
        )

    policy.is_enabled = True
    await service_context.session.commit()


@pytest.mark.asyncio
async def test_service_falls_back_to_secondary_provider(
    service_context,
    fallback_catalog,
):
    """Verify retryable primary failure followed by secondary success."""

    # 1. Configure two independent provider adapters.
    registry = ProviderRegistry()

    registry.register(
        NamedMockProvider(
            "mock",
            failure_mode="retryable",
        )
    )

    registry.register(
        NamedMockProvider(
            fallback_catalog["secondary_key"],
        )
    )

    trace_id = uuid4().hex

    # 2. Execute the request using our isolated gateway model.
    response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=trace_id,
    )

    # 3. Verify the successful API response.
    assert response.object == "chat.completion"
    assert response.gateway.provider == fallback_catalog["secondary_key"]
    assert response.gateway.actual_model == "mock-secondary-v1"
    assert response.gateway.fallback_used is True
    assert response.gateway.attempt_count == 2
    assert response.gateway.request_id == f"req_{trace_id}"

    assert response.choices[0].message.content == (
        "Mock response to: Explain an LLM gateway."
    )

    # 4. Verify the persisted gateway request.
    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == trace_id)
    )

    assert request_record is not None
    assert request_record.status == "succeeded"
    assert request_record.error_code is None
    assert request_record.trace_id == trace_id

    # 5. Verify database routing priorities.
    target_rows = (
        await service_context.session.execute(
            select(
                RoutingPolicyTarget.priority,
                Provider.provider_key,
            )
            .join(
                Provider,
                Provider.id == RoutingPolicyTarget.provider_id,
            )
            .where(
                RoutingPolicyTarget.routing_policy_id == fallback_catalog["policy_id"]
            )
            .order_by(RoutingPolicyTarget.priority.asc())
        )
    ).all()

    assert target_rows == [
        (1, "mock"),
        (2, fallback_catalog["secondary_key"]),
    ]

    # 6. Retrieve attempts in their actual execution order.
    attempt_rows = (
        await service_context.session.execute(
            select(
                RequestAttempt,
                Provider.provider_key,
                ProviderModel.provider_model_name,
            )
            .join(
                Provider,
                Provider.id == RequestAttempt.provider_id,
            )
            .join(
                ProviderModel,
                (ProviderModel.id == RequestAttempt.model_id)
                & (ProviderModel.provider_id == RequestAttempt.provider_id),
            )
            .where(RequestAttempt.request_id == request_record.id)
            .order_by(RequestAttempt.attempt_number.asc())
        )
    ).all()

    assert len(attempt_rows) == 2

    # 7. Verify the primary provider failed.
    first_attempt, first_provider, first_model = attempt_rows[0]

    assert first_provider == "mock"
    assert first_model == "mock-chat-v1"
    assert first_attempt.attempt_number == 1
    assert first_attempt.status == "failed"
    assert first_attempt.is_fallback is False
    assert first_attempt.http_status_code == 503
    assert first_attempt.error_code == "mock_transient_error"
    assert first_attempt.latency_ms is not None

    # 8. Verify the secondary provider succeeded.
    second_attempt, second_provider, second_model = attempt_rows[1]

    assert second_provider == fallback_catalog["secondary_key"]
    assert second_model == "mock-secondary-v1"
    assert second_attempt.attempt_number == 2
    assert second_attempt.status == "succeeded"
    assert second_attempt.is_fallback is True
    assert second_attempt.http_status_code == 200
    assert second_attempt.error_code is None
    assert second_attempt.latency_ms is not None

    # 9. Usage should only be recorded for the successful attempt.
    usage_records = (
        await service_context.session.scalars(
            select(UsageRecord).where(
                UsageRecord.request_attempt_id.in_(
                    [first_attempt.id, second_attempt.id]
                )
            )
        )
    ).all()

    assert len(usage_records) == 1
    assert usage_records[0].request_attempt_id == second_attempt.id
    assert usage_records[0].usage_source == "gateway_estimated"


@pytest.mark.asyncio
async def test_service_fails_when_all_providers_fail(
    service_context,
    fallback_catalog,
):
    registry = ProviderRegistry()

    registry.register(NamedMockProvider("mock", failure_mode="retryable"))
    registry.register(
        NamedMockProvider(
            fallback_catalog["secondary_key"],
            failure_mode="retryable",
        )
    )

    trace_id = uuid4().hex

    with pytest.raises(ProviderExecutionFailedError) as exc_info:
        await execute_service(
            service_context,
            registry,
            make_request(model=fallback_catalog["alias"]),
            trace_id=trace_id,
        )

    assert exc_info.value.code == "mock_transient_error"

    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == trace_id)
    )

    assert request_record is not None
    assert request_record.status == "failed"
    assert request_record.error_code == "mock_transient_error"

    attempts = (
        await service_context.session.scalars(
            select(RequestAttempt)
            .where(RequestAttempt.request_id == request_record.id)
            .order_by(RequestAttempt.attempt_number.asc())
        )
    ).all()

    assert len(attempts) == 2

    assert [attempt.status for attempt in attempts] == [
        "failed",
        "failed",
    ]

    assert [attempt.is_fallback for attempt in attempts] == [
        False,
        True,
    ]

    assert [attempt.http_status_code for attempt in attempts] == [
        503,
        503,
    ]

    assert all(attempt.error_code == "mock_transient_error" for attempt in attempts)

    assert all(attempt.latency_ms is not None for attempt in attempts)

    usage_count = await service_context.session.scalar(
        select(func.count())
        .select_from(UsageRecord)
        .where(UsageRecord.request_attempt_id.in_([attempt.id for attempt in attempts]))
    )

    assert usage_count == 0


@pytest.mark.asyncio
async def test_service_does_not_fallback_after_non_retryable_error(
    service_context,
    fallback_catalog,
):
    registry = ProviderRegistry()

    registry.register(NonRetryableMockProvider("mock"))

    # This provider succeeds if called, but should never be reached.
    registry.register(NamedMockProvider(fallback_catalog["secondary_key"]))

    trace_id = uuid4().hex

    with pytest.raises(ProviderExecutionFailedError) as exc_info:
        await execute_service(
            service_context,
            registry,
            make_request(model=fallback_catalog["alias"]),
            trace_id=trace_id,
        )

    assert exc_info.value.code == "mock_permanent_error"

    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == trace_id)
    )

    assert request_record is not None
    assert request_record.status == "failed"
    assert request_record.error_code == "mock_permanent_error"

    attempts = (
        await service_context.session.scalars(
            select(RequestAttempt)
            .where(RequestAttempt.request_id == request_record.id)
            .order_by(RequestAttempt.attempt_number.asc())
        )
    ).all()

    # The secondary provider must never have been attempted.
    assert len(attempts) == 1

    attempt = attempts[0]

    assert attempt.attempt_number == 1
    assert attempt.status == "failed"
    assert attempt.is_fallback is False
    assert attempt.http_status_code == 400
    assert attempt.error_code == "mock_permanent_error"
    assert attempt.latency_ms is not None


@pytest.mark.asyncio
async def test_service_skips_open_primary_and_uses_fallback(
    service_context,
    fallback_catalog,
    routing_circuit_breaker,
):
    """Verify Redis circuit state changes actual gateway routing."""

    registry = ProviderRegistry()

    # Primary fails once with a retryable error.
    registry.register(
        NamedMockProvider(
            "mock",
            failure_mode="retryable",
        )
    )

    # Secondary is healthy.
    registry.register(
        NamedMockProvider(
            fallback_catalog["secondary_key"],
        )
    )

    # First request opens the primary circuit.
    first_trace_id = uuid4().hex

    first_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=first_trace_id,
        circuit_breaker=routing_circuit_breaker,
    )

    assert first_response.gateway.provider == fallback_catalog["secondary_key"]
    assert first_response.gateway.fallback_used is True
    assert first_response.gateway.attempt_count == 2

    first_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == first_trace_id)
    )

    assert first_record is not None
    assert first_record.status == "succeeded"

    first_attempts = (
        await service_context.session.scalars(
            select(RequestAttempt)
            .where(RequestAttempt.request_id == first_record.id)
            .order_by(RequestAttempt.attempt_number.asc())
        )
    ).all()

    assert len(first_attempts) == 2
    assert first_attempts[0].provider_id == (fallback_catalog["primary_provider_id"])
    assert first_attempts[0].status == "failed"

    assert first_attempts[1].provider_id == (fallback_catalog["secondary_provider_id"])
    assert first_attempts[1].status == "succeeded"

    # Verify that opening the circuit generated a PostgreSQL event.
    opened_event = await service_context.session.scalar(
        select(ProviderHealthEvent).where(
            ProviderHealthEvent.provider_id == fallback_catalog["primary_provider_id"],
            ProviderHealthEvent.event_type == "circuit_opened",
            ProviderHealthEvent.details["request_id"].astext == f"req_{first_trace_id}",
        )
    )

    assert opened_event is not None
    assert opened_event.severity == "critical"

    # Second request must skip the OPEN primary provider.
    second_trace_id = uuid4().hex

    second_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=second_trace_id,
        circuit_breaker=routing_circuit_breaker,
    )

    assert second_response.gateway.provider == fallback_catalog["secondary_key"]
    assert second_response.gateway.fallback_used is True

    # Only one provider actually executed.
    assert second_response.gateway.attempt_count == 1
    assert second_response.gateway.request_id == f"req_{second_trace_id}"

    second_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == second_trace_id)
    )

    assert second_record is not None
    assert second_record.status == "succeeded"

    second_attempts = (
        await service_context.session.scalars(
            select(RequestAttempt).where(RequestAttempt.request_id == second_record.id)
        )
    ).all()

    assert len(second_attempts) == 1

    second_attempt = second_attempts[0]

    assert second_attempt.provider_id == (fallback_catalog["secondary_provider_id"])
    assert second_attempt.attempt_number == 1
    assert second_attempt.is_fallback is True
    assert second_attempt.status == "succeeded"


@pytest.mark.asyncio
async def test_service_recovers_primary_provider_after_half_open_probe(
    service_context,
    fallback_catalog,
    routing_circuit_breaker,
):
    """Verify provider recovery through actual gateway routing."""

    registry = ProviderRegistry()

    primary_adapter = NamedMockProvider(
        "mock",
        failure_mode="retryable",
    )

    registry.register(primary_adapter)

    registry.register(NamedMockProvider(fallback_catalog["secondary_key"]))

    # 1. First request: primary fails and secondary succeeds.
    first_trace_id = uuid4().hex

    first_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=first_trace_id,
        circuit_breaker=routing_circuit_breaker,
    )

    assert first_response.gateway.provider == fallback_catalog["secondary_key"]
    assert first_response.gateway.fallback_used is True
    assert first_response.gateway.attempt_count == 2

    # Verify the primary circuit is OPEN.
    state_key, _ = routing_circuit_breaker._keys("mock")

    state = await routing_circuit_breaker.redis.hget(
        state_key,
        "state",
    )

    assert state == "open"

    # 2. Simulate the cooldown expiring.
    await routing_circuit_breaker.redis.hset(
        state_key,
        "open_until_ms",
        0,
    )

    # The primary provider is now healthy.
    primary_adapter.failure_mode = "none"

    # 3. Second request: primary receives the HALF_OPEN probe.
    recovery_trace_id = uuid4().hex

    recovery_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=recovery_trace_id,
        circuit_breaker=routing_circuit_breaker,
    )

    assert recovery_response.gateway.provider == "mock"
    assert recovery_response.gateway.fallback_used is False
    assert recovery_response.gateway.attempt_count == 1
    assert recovery_response.gateway.request_id == f"req_{recovery_trace_id}"

    # 4. Verify the primary circuit returned to CLOSED.
    state = await routing_circuit_breaker.redis.hget(
        state_key,
        "state",
    )

    assert state == "closed"

    failures = await routing_circuit_breaker.redis.hget(
        state_key,
        "failures",
    )

    assert int(failures) == 0

    # 5. Verify the recovery request executed only on the primary.
    recovery_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == recovery_trace_id)
    )

    assert recovery_record is not None
    assert recovery_record.status == "succeeded"

    recovery_attempts = (
        await service_context.session.scalars(
            select(RequestAttempt).where(
                RequestAttempt.request_id == recovery_record.id
            )
        )
    ).all()

    assert len(recovery_attempts) == 1

    assert recovery_attempts[0].provider_id == (fallback_catalog["primary_provider_id"])

    assert recovery_attempts[0].status == "succeeded"
    assert recovery_attempts[0].is_fallback is False

    # 6. Verify PostgreSQL recorded the complete recovery lifecycle.
    expected_events = {
        "circuit_half_open",
        "recovery_succeeded",
        "circuit_closed",
    }

    recorded_events = (
        await service_context.session.scalars(
            select(ProviderHealthEvent.event_type).where(
                ProviderHealthEvent.provider_id
                == fallback_catalog["primary_provider_id"],
                ProviderHealthEvent.details["request_id"].astext
                == f"req_{recovery_trace_id}",
            )
        )
    ).all()

    assert set(recorded_events) == expected_events

    # 7. A subsequent request should use the recovered primary normally.
    final_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=uuid4().hex,
        circuit_breaker=routing_circuit_breaker,
    )

    assert final_response.gateway.provider == "mock"
    assert final_response.gateway.fallback_used is False
    assert final_response.gateway.attempt_count == 1


@pytest.mark.asyncio
async def test_service_reopens_circuit_after_failed_recovery_probe(
    service_context,
    fallback_catalog,
    routing_circuit_breaker,
):
    """Verify a failed HALF_OPEN probe reopens the provider circuit."""

    registry = ProviderRegistry()

    primary_adapter = NamedMockProvider(
        "mock",
        failure_mode="retryable",
    )

    registry.register(primary_adapter)
    registry.register(NamedMockProvider(fallback_catalog["secondary_key"]))

    # First request opens the primary circuit.
    first_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=uuid4().hex,
        circuit_breaker=routing_circuit_breaker,
    )

    assert first_response.gateway.provider == fallback_catalog["secondary_key"]
    assert first_response.gateway.fallback_used is True

    state_key, _ = routing_circuit_breaker._keys("mock")

    state = await routing_circuit_breaker.redis.hget(
        state_key,
        "state",
    )
    assert state == "open"

    # Expire the cooldown without waiting 30 seconds.
    await routing_circuit_breaker.redis.hset(
        state_key,
        "open_until_ms",
        0,
    )

    # Primary remains unhealthy and fails its recovery probe.
    recovery_trace_id = uuid4().hex

    recovery_response = await execute_service(
        service_context,
        registry,
        make_request(model=fallback_catalog["alias"]),
        trace_id=recovery_trace_id,
        circuit_breaker=routing_circuit_breaker,
    )

    assert recovery_response.gateway.provider == fallback_catalog["secondary_key"]
    assert recovery_response.gateway.fallback_used is True
    assert recovery_response.gateway.attempt_count == 2

    # Circuit must be OPEN again.
    state = await routing_circuit_breaker.redis.hget(
        state_key,
        "state",
    )
    assert state == "open"

    # Both attempts must be persisted.
    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == recovery_trace_id)
    )

    assert request_record is not None
    assert request_record.status == "succeeded"

    attempts = (
        await service_context.session.scalars(
            select(RequestAttempt)
            .where(RequestAttempt.request_id == request_record.id)
            .order_by(RequestAttempt.attempt_number.asc())
        )
    ).all()

    assert len(attempts) == 2
    assert attempts[0].status == "failed"
    assert attempts[1].status == "succeeded"

    assert attempts[0].provider_id == fallback_catalog["primary_provider_id"]
    assert attempts[1].provider_id == fallback_catalog["secondary_provider_id"]

    # Verify the recovery failure and reopening events.
    event_types = (
        await service_context.session.scalars(
            select(ProviderHealthEvent.event_type).where(
                ProviderHealthEvent.provider_id
                == fallback_catalog["primary_provider_id"],
                ProviderHealthEvent.details["request_id"].astext
                == f"req_{recovery_trace_id}",
            )
        )
    ).all()

    assert set(event_types) == {
        "circuit_half_open",
        "circuit_opened",
    }


@pytest.mark.asyncio
async def test_service_returns_unavailable_when_all_provider_circuits_open(
    service_context,
    fallback_catalog,
    routing_circuit_breaker,
):
    """Verify that requests fail cleanly when every provider is OPEN."""

    registry = ProviderRegistry()

    registry.register(NamedMockProvider("mock", failure_mode="retryable"))
    registry.register(
        NamedMockProvider(
            fallback_catalog["secondary_key"],
            failure_mode="retryable",
        )
    )

    # First request: both providers fail and their circuits open.
    first_trace_id = uuid4().hex

    with pytest.raises(ProviderExecutionFailedError):
        await execute_service(
            service_context,
            registry,
            make_request(model=fallback_catalog["alias"]),
            trace_id=first_trace_id,
            circuit_breaker=routing_circuit_breaker,
        )

    # Confirm that both circuits are OPEN.
    for provider_key in (
        "mock",
        fallback_catalog["secondary_key"],
    ):
        state_key, _ = routing_circuit_breaker._keys(provider_key)

        state = await routing_circuit_breaker.redis.hget(
            state_key,
            "state",
        )

        assert state == "open"

    # Second request: both providers must be skipped.
    second_trace_id = uuid4().hex

    with pytest.raises(NoAvailableProviderError) as exc_info:
        await execute_service(
            service_context,
            registry,
            make_request(model=fallback_catalog["alias"]),
            trace_id=second_trace_id,
            circuit_breaker=routing_circuit_breaker,
        )

    assert exc_info.value.code == "no_provider_available"

    # Verify the request was persisted as failed.
    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == second_trace_id)
    )

    assert request_record is not None
    assert request_record.status == "failed"
    assert request_record.error_code == "circuit_open"

    # Neither provider should have generated an attempt.
    attempt_count = await service_context.session.scalar(
        select(func.count())
        .select_from(RequestAttempt)
        .where(RequestAttempt.request_id == request_record.id)
    )

    assert attempt_count == 0


@pytest.mark.asyncio
async def test_service_continues_when_redis_is_unavailable(
    service_context,
    fallback_catalog,
):
    """Verify the gateway follows its fail-open Redis outage policy."""

    redis_client = Redis.from_url(
        "redis://127.0.0.1:1/0",
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=0.1,
        socket_timeout=0.1,
    )

    circuit_breaker = CircuitBreakerManager(redis_client)

    registry = ProviderRegistry()

    registry.register(NamedMockProvider("mock", failure_mode="retryable"))

    registry.register(NamedMockProvider(fallback_catalog["secondary_key"]))

    trace_id = uuid4().hex

    try:
        response = await execute_service(
            service_context,
            registry,
            make_request(model=fallback_catalog["alias"]),
            trace_id=trace_id,
            circuit_breaker=circuit_breaker,
        )

        # Primary failure must not prevent fallback.
        assert response.gateway.provider == fallback_catalog["secondary_key"]
        assert response.gateway.fallback_used is True
        assert response.gateway.attempt_count == 2
        assert response.gateway.request_id == f"req_{trace_id}"

        # Both providers should have executed normally.
        request_record = await service_context.session.scalar(
            select(GatewayRequest).where(GatewayRequest.trace_id == trace_id)
        )

        assert request_record is not None
        assert request_record.status == "succeeded"

        attempts = (
            await service_context.session.scalars(
                select(RequestAttempt)
                .where(RequestAttempt.request_id == request_record.id)
                .order_by(RequestAttempt.attempt_number.asc())
            )
        ).all()

        assert len(attempts) == 2
        assert attempts[0].status == "failed"
        assert attempts[1].status == "succeeded"

    finally:
        await redis_client.aclose()


@pytest.mark.asyncio
async def test_non_retryable_error_during_half_open_closes_circuit(
    service_context,
    fallback_catalog,
    routing_circuit_breaker,
):
    """A reachable provider's permanent error must not reopen its circuit."""

    registry = ProviderRegistry()

    registry.register(NonRetryableMockProvider("mock"))
    registry.register(NamedMockProvider(fallback_catalog["secondary_key"]))

    # Open the primary circuit.
    permission = await routing_circuit_breaker.allow_request("mock")

    assert permission.allowed
    assert permission.state == "closed"

    transition = await routing_circuit_breaker.record_failure(
        "mock",
        permission,
    )

    assert transition is not None
    assert transition.current_state == "open"

    state_key, lock_key = routing_circuit_breaker._keys("mock")

    # Expire cooldown to permit a HALF_OPEN recovery probe.
    await routing_circuit_breaker.redis.hset(
        state_key,
        "open_until_ms",
        0,
    )

    trace_id = uuid4().hex

    # The primary responds, but with a non-retryable error.
    with pytest.raises(ProviderExecutionFailedError) as exc_info:
        await execute_service(
            service_context,
            registry,
            make_request(model=fallback_catalog["alias"]),
            trace_id=trace_id,
            circuit_breaker=routing_circuit_breaker,
        )

    assert exc_info.value.code == "mock_permanent_error"

    # Circuit should close because the provider responded.
    state = await routing_circuit_breaker.redis.hget(
        state_key,
        "state",
    )

    assert state == "closed"

    failures = await routing_circuit_breaker.redis.hget(
        state_key,
        "failures",
    )

    assert int(failures) == 0

    # Recovery probe lock must be released.
    assert await routing_circuit_breaker.redis.exists(lock_key) == 0

    # The request itself remains failed.
    request_record = await service_context.session.scalar(
        select(GatewayRequest).where(GatewayRequest.trace_id == trace_id)
    )

    assert request_record is not None
    assert request_record.status == "failed"
    assert request_record.error_code == "mock_permanent_error"

    # Only the primary was attempted; the secondary was not called.
    attempts = (
        await service_context.session.scalars(
            select(RequestAttempt).where(RequestAttempt.request_id == request_record.id)
        )
    ).all()

    assert len(attempts) == 1
    assert attempts[0].provider_id == fallback_catalog["primary_provider_id"]
    assert attempts[0].status == "failed"
    assert attempts[0].http_status_code == 400

    # Verify the recovery lifecycle in PostgreSQL.
    events = (
        await service_context.session.scalars(
            select(ProviderHealthEvent.event_type).where(
                ProviderHealthEvent.provider_id
                == fallback_catalog["primary_provider_id"],
                ProviderHealthEvent.details["request_id"].astext == f"req_{trace_id}",
            )
        )
    ).all()

    assert set(events) == {
        "circuit_half_open",
        "recovery_succeeded",
        "circuit_closed",
    }
