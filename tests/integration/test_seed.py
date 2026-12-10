import pytest
import pytest_asyncio
from sqlalchemy import delete, event, func, select

from llm_gateway.db.models import (
    GatewayModel,
    Provider,
    ProviderModel,
    RoutingPolicy,
    RoutingPolicyTarget,
)
from llm_gateway.db.seed import seed_database
from llm_gateway.db.session import SessionFactory, engine


async def clear_seed_records() -> None:
    """Remove only records belonging to the development seed."""

    async with SessionFactory() as session:
        async with session.begin():
            policy_ids = select(RoutingPolicy.id).where(
                RoutingPolicy.name == "default-fallback"
            )
            provider_ids = select(Provider.id).where(Provider.provider_key == "mock")

            await session.execute(
                delete(RoutingPolicyTarget).where(
                    RoutingPolicyTarget.routing_policy_id.in_(policy_ids)
                )
            )
            await session.execute(
                delete(GatewayModel).where(GatewayModel.alias == "smart-chat")
            )
            await session.execute(
                delete(RoutingPolicy).where(RoutingPolicy.name == "default-fallback")
            )
            await session.execute(
                delete(ProviderModel).where(
                    ProviderModel.provider_id.in_(provider_ids),
                    ProviderModel.provider_model_name == "mock-chat-v1",
                )
            )
            await session.execute(
                delete(Provider).where(Provider.provider_key == "mock")
            )


@pytest_asyncio.fixture
async def clean_seed_catalog():
    """Give each test a clean catalog and an isolated DB connection pool."""

    # Prevent asyncpg connections from leaking across event loops.
    await engine.dispose()
    await clear_seed_records()

    try:
        yield
    finally:
        await clear_seed_records()
        await engine.dispose()


async def count_records(session, model) -> int:
    result = await session.scalar(select(func.count()).select_from(model))
    return result or 0


@pytest.mark.asyncio
async def test_seed_creates_complete_catalog(clean_seed_catalog):
    created = await seed_database()

    assert all(created.values())
    assert len(created) == 5

    async with SessionFactory() as session:
        # The isolated test database contains no original providers.
        assert await count_records(session, Provider) == 1
        assert await count_records(session, ProviderModel) == 1
        assert await count_records(session, RoutingPolicy) == 1
        assert await count_records(session, GatewayModel) == 1
        assert await count_records(session, RoutingPolicyTarget) == 1

        result = await session.execute(
            select(
                Provider.provider_key,
                ProviderModel.provider_model_name,
                RoutingPolicy.name,
                GatewayModel.alias,
                RoutingPolicyTarget.priority,
            )
            .join(
                ProviderModel,
                ProviderModel.provider_id == Provider.id,
            )
            .join(
                RoutingPolicyTarget,
                (RoutingPolicyTarget.provider_id == Provider.id)
                & (RoutingPolicyTarget.model_id == ProviderModel.id),
            )
            .join(
                RoutingPolicy,
                RoutingPolicy.id == RoutingPolicyTarget.routing_policy_id,
            )
            .join(
                GatewayModel,
                GatewayModel.routing_policy_id == RoutingPolicy.id,
            )
            .where(Provider.provider_key == "mock")
        )

        row = result.one()

        assert row.provider_key == "mock"
        assert row.provider_model_name == "mock-chat-v1"
        assert row.name == "default-fallback"
        assert row.alias == "smart-chat"
        assert row.priority == 1


@pytest.mark.asyncio
async def test_seed_is_idempotent(clean_seed_catalog):
    first_run = await seed_database()
    second_run = await seed_database()

    assert all(first_run.values())
    assert not any(second_run.values())

    async with SessionFactory() as session:
        assert await count_records(session, Provider) == 1
        assert await count_records(session, ProviderModel) == 1
        assert await count_records(session, RoutingPolicy) == 1
        assert await count_records(session, GatewayModel) == 1
        assert await count_records(session, RoutingPolicyTarget) == 1


@pytest.mark.asyncio
async def test_seed_preserves_existing_provider(clean_seed_catalog):
    async with SessionFactory() as session:
        async with session.begin():
            session.add(
                Provider(
                    provider_key="mock",
                    display_name="Custom Mock Provider",
                    base_url="http://custom.local",
                    credential_ref="custom-secret-ref",
                    is_enabled=False,
                )
            )

    created = await seed_database()

    assert created["provider:mock"] is False

    async with SessionFactory() as session:
        provider = await session.scalar(
            select(Provider).where(Provider.provider_key == "mock")
        )

        assert provider is not None
        assert provider.display_name == "Custom Mock Provider"
        assert provider.base_url == "http://custom.local"
        assert provider.credential_ref == "custom-secret-ref"
        assert provider.is_enabled is False


@pytest.mark.asyncio
async def test_seed_rolls_back_after_failure(clean_seed_catalog):
    def fail_gateway_model_insert(
        connection,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        if "insert into gateway_models" in statement.lower():
            raise RuntimeError("Simulated gateway model insertion failure")

    event.listen(
        engine.sync_engine,
        "before_cursor_execute",
        fail_gateway_model_insert,
    )

    try:
        with pytest.raises(
            RuntimeError,
            match="Simulated gateway model insertion failure",
        ):
            await seed_database()
    finally:
        event.remove(
            engine.sync_engine,
            "before_cursor_execute",
            fail_gateway_model_insert,
        )

    async with SessionFactory() as session:
        # All earlier inserts must have been rolled back.
        assert await count_records(session, Provider) == 0
        assert await count_records(session, ProviderModel) == 0
        assert await count_records(session, RoutingPolicy) == 0
        assert await count_records(session, GatewayModel) == 0
        assert await count_records(session, RoutingPolicyTarget) == 0
